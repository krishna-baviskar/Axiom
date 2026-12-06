"""Phase 7 tests: Pint units, hydraulic/electrical/mechanical proofs, Z3 cores, counterfactuals, and API."""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.core.config import Settings
from axiom.engineering import (
    CoreMinimalityKind,
    CounterfactualRequest,
    FindingCategory,
    analyze_conflict_core,
    compile_scope_constraints,
    convert_pressure_to_head,
    normalize_engineering_quantity,
    normalize_range_and_tolerance,
    parse_decimal_safely,
    run_engineering_validation,
    simulate_counterfactual_scenario,
)
from axiom.documents import DocumentCoordinate, TextSpanOffset
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass, QuantityObservation
from axiom.entities.quantity_resolver import ReconciledQuantities
from axiom.main import create_app
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
from axiom.requirements.models import (
    ComparisonOperator,
    OperatingCondition,
    ParameterValueType,
    RequirementCategory,
    TechnicalRequirementIR,
    ToleranceSpec,
)
from axiom.requirements.statuses import DataOriginKind


def _tech_req(
    param: str,
    val: str,
    unit: str | None = None,
    *,
    pump_id: str | None = "pump-1",
    cat: RequirementCategory = RequirementCategory.HYDRAULIC,
    op: ComparisonOperator = ComparisonOperator.EQ,
    case: str = "rated",
    wording: str | None = None,
) -> TechnicalRequirementIR:
    norm = normalize_engineering_quantity(val, unit)
    source = wording or f"{param}: {val} {unit or ''}".strip()
    return TechnicalRequirementIR(
        requirement_id=f"req-{param}-{uuid.uuid4().hex[:6]}",
        tender_id="pack-p7",
        associated_pump_id=pump_id,
        project_scope="pump" if pump_id else "project_wide",
        category=cat,
        canonical_parameter_name=param,
        original_wording=source,
        original_value=val,
        original_unit=unit,
        normalized_value=norm.decimal_value if norm.decimal_value is not None else val,
        normalized_unit=norm.canonical_unit,
        value_type=ParameterValueType.SCALAR,
        comparison_operator=op,
        operating_condition=OperatingCondition(case_name=case),
        evidence_references=[EvidenceRef(
            document_id="synthetic-spec",
            evidence_id="synthetic-evidence",
            source_fragment_id="synthetic-clause",
            coordinate=DocumentCoordinate(document_id="synthetic-spec", page_number=1),
            exact_supporting_text=source,
            text_span=TextSpanOffset(char_start=0, char_end=len(source)),
            extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
            source_content_hash="a" * 64,
        )],
    )


def test_controlled_pint_units_locales_ranges_and_density_gate() -> None:
    assert parse_decimal_safely("1,250.50") == Decimal("1250.50")
    assert parse_decimal_safely("1.250,75") == Decimal("1250.75")
    assert parse_decimal_safely("1 250,25") == Decimal("1250.25")

    us = normalize_engineering_quantity("100", "usgpm")
    imp = normalize_engineering_quantity("100", "igpm")
    ambig = normalize_engineering_quantity("100", "gpm")
    assert us.decimal_value is not None and imp.decimal_value is not None
    assert imp.decimal_value > us.decimal_value  # 100 igpm (~27.28) > 100 usgpm (~22.71)
    assert ambig.ambiguous_unit_note is not None

    lh = normalize_engineering_quantity("3,600", "L/h")
    assert lh.decimal_value == Decimal("3.6")

    hp_mech = normalize_engineering_quantity("100", "HP")
    hp_metric = normalize_engineering_quantity("100", "PS")
    assert hp_mech.decimal_value is not None and hp_metric.decimal_value is not None
    assert hp_mech.decimal_value > hp_metric.decimal_value
    assert hp_mech.ambiguous_unit_note is not None

    rng = normalize_range_and_tolerance(
        lower_raw="100",
        upper_raw="200",
        raw_unit="L/s",
        tolerance=ToleranceSpec(plus=Decimal("5"), minus=Decimal("5"), basis="percentage"),
    )
    assert rng.lower_decimal == Decimal("360")
    assert rng.upper_decimal == Decimal("720")
    assert rng.tolerance_plus_abs == Decimal("36")

    # Never convert pressure to head without density or explicit convention
    blocked = convert_pressure_to_head(Decimal("10"), "bar")
    assert blocked.blocked_missing_density is True
    assert blocked.head_m is None

    with_rho = convert_pressure_to_head(Decimal("10"), "bar", stated_density_kg_m3=Decimal("1000"))
    assert with_rho.blocked_missing_density is False
    assert with_rho.head_m is not None
    assert Decimal("101.9") < with_rho.head_m < Decimal("102.05")


def test_valid_specification_reproducible_physics_and_caching() -> None:
    pump = PumpEntityModel(
        pump_id="p-valid",
        tender_id="pack-p7",
        equipment_tags=["P-101"],
        lifecycle_classification=PumpLifecycleClass.NEW_EQUIPMENT,
    )
    qty = ReconciledQuantities(
        pump_id="p-valid",
        total_supply_quantity=2,
        operating_quantity=1,
        standby_quantity=1,
    )
    reqs = [
        _tech_req("rated_flow", "180", "m3/h", pump_id="p-valid"),
        _tech_req("differential_head", "50", "m", pump_id="p-valid"),
        _tech_req("fluid_density", "1000", "kg/m3", pump_id="p-valid", cat=RequirementCategory.FLUID_PROPERTIES),
        _tech_req("efficiency", "75", "%", pump_id="p-valid"),
        _tech_req("motor_power", "45", "kW", pump_id="p-valid", cat=RequirementCategory.DRIVER_ELECTRICAL),
        _tech_req("npsha", "6.0", "m", pump_id="p-valid"),
        _tech_req("npshr_limit", "2.5", "m", pump_id="p-valid"),
        _tech_req("motor_voltage", "415", "V", pump_id="p-valid", cat=RequirementCategory.DRIVER_ELECTRICAL),
        _tech_req("motor_frequency", "50", "Hz", pump_id="p-valid", cat=RequirementCategory.DRIVER_ELECTRICAL),
        _tech_req("rotational_speed", "1450", "RPM", pump_id="p-valid"),
        _tech_req("casing_material", "SS316L", None, pump_id="p-valid", cat=RequirementCategory.MATERIALS),
    ]
    report = run_engineering_validation(
        tender_id="pack-p7",
        pumps=[pump],
        quantities_by_pump={"p-valid": qty},
        technical_requirements=reqs,
    )
    assert report.definite_contradictions_count == 0
    assert report.calculations[0].origin_kind == DataOriginKind.DERIVED_ENGINEERING_CALCULATION
    # Independent reproduction: 1000 * 9.80665 * (180/3600) * 50 / 1000 = 24.517 kW hyd; / 0.75 = 32.689 kW shaft
    assert report.calculations[0].outputs["hydraulic_power_kw"] == "24.517"
    assert report.calculations[0].outputs["shaft_power_kw"] == "32.689"
    assert report.requires_pump_curve_and_oem_data is True
    assert report.conflict_cores[0].is_satisfiable is True

    # Identical inputs hit deterministic cache cleanly
    report2 = run_engineering_validation(
        tender_id="pack-p7",
        pumps=[pump],
        quantities_by_pump={"p-valid": qty},
        technical_requirements=reqs,
    )
    assert report2.cache_hits >= 1


def test_physical_contradictions_missing_inputs_and_operating_case_guards() -> None:
    # 1. Missing density -> never invents 1000 kg/m3
    pump_miss = PumpEntityModel(pump_id="p-miss", tender_id="pack-p7", equipment_tags=["P-201"])
    miss_rep = run_engineering_validation(
        tender_id="pack-p7",
        pumps=[pump_miss],
        quantities_by_pump={},
        technical_requirements=[
            _tech_req("rated_flow", "150", "m3/h", pump_id="p-miss"),
            _tech_req("differential_head", "40", "m", pump_id="p-miss"),
        ],
        use_cache=False,
    )
    assert miss_rep.indeterminate_missing_count == 1
    assert "fluid_density" in miss_rep.calculations[0].explanation

    # 2. Incompatible operating cases (rated flow + shutoff head only) -> blocked!
    pump_op = PumpEntityModel(pump_id="p-op", tender_id="pack-p7", equipment_tags=["P-301"])
    op_rep = run_engineering_validation(
        tender_id="pack-p7",
        pumps=[pump_op],
        quantities_by_pump={},
        technical_requirements=[
            _tech_req("rated_flow", "120", "m3/h", pump_id="p-op", case="rated"),
            _tech_req("differential_head", "95", "m", pump_id="p-op", case="shutoff"),
            _tech_req("fluid_density", "1000", "kg/m3", pump_id="p-op", cat=RequirementCategory.FLUID_PROPERTIES),
        ],
        use_cache=False,
    )
    assert any(f.rule_id == "ENG-OP-001" for f in op_rep.findings)
    assert op_rep.indeterminate_missing_count == 1

    # 3. Multiple definite physical + electrical + mechanical + quantity contradictions + corrosion advisory
    dummy_ev = EvidenceRef(
        evidence_id="ev-qty",
        source_fragment_id="f-qty",
        document_id="d-qty",
        coordinate=DocumentCoordinate(document_id="d-qty", page_number=1, text_span=TextSpanOffset(char_start=0, char_end=8)),
        text_span=TextSpanOffset(char_start=0, char_end=8),
        exact_supporting_text="BOQ Qty",
        extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
        support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
        source_content_hash="a" * 64,
    )
    pump_bad = PumpEntityModel(
        pump_id="p-bad",
        tender_id="pack-p7",
        equipment_tags=["P-401"],
        quantity_observations=[
            QuantityObservation(quantity_kind="total", count=3, raw_text="BOQ Qty: 3", evidence=dummy_ev),
            QuantityObservation(quantity_kind="total", count=5, raw_text="DS Qty: 5", evidence=dummy_ev),
        ],
    )
    bad_qty = ReconciledQuantities(
        pump_id="p-bad",
        total_supply_quantity=3,
        operating_quantity=1,
        standby_quantity=1,
    )
    bad_rep = run_engineering_validation(
        tender_id="pack-p7",
        pumps=[pump_bad],
        quantities_by_pump={"p-bad": bad_qty},
        technical_requirements=[
            _tech_req("rated_flow", "180", "m3/h", pump_id="p-bad"),
            _tech_req("minimum_flow", "210", "m3/h", pump_id="p-bad"),  # Q_min > Q_rated!
            _tech_req("differential_head", "60", "m", pump_id="p-bad"),
            _tech_req("fluid_density", "1000", "kg/m3", pump_id="p-bad", cat=RequirementCategory.FLUID_PROPERTIES),
            _tech_req("fluid_type", "Seawater 3.5%", None, pump_id="p-bad", cat=RequirementCategory.FLUID_PROPERTIES),
            _tech_req("efficiency", "112", "%", pump_id="p-bad"),  # > 100%!
            _tech_req("motor_power", "22", "kW", pump_id="p-bad", cat=RequirementCategory.DRIVER_ELECTRICAL),  # undersized!
            _tech_req("npsha", "2.0", "m", pump_id="p-bad"),
            _tech_req("npshr_limit", "3.5", "m", pump_id="p-bad"),  # cavitation!
            _tech_req("motor_voltage", "415", "V", pump_id="p-bad", cat=RequirementCategory.DRIVER_ELECTRICAL),
            _tech_req("motor_voltage", "690", "V", pump_id="p-bad", cat=RequirementCategory.DRIVER_ELECTRICAL),
            _tech_req("casing_material", "Carbon Steel WCB", None, pump_id="p-bad", cat=RequirementCategory.MATERIALS),
            _tech_req("casing_material", "SS316L", None, pump_id="p-bad", cat=RequirementCategory.MATERIALS),
        ],
        use_cache=False,
    )
    rules_hit = {f.rule_id for f in bad_rep.findings}
    assert {"ENG-HYD-001", "ENG-HYD-002", "ENG-HYD-003", "ENG-HYD-004", "ENG-ELC-001", "ENG-MEC-001", "ENG-MEC-002", "ENG-QTY-001"}.issubset(rules_hit)
    assert any(f.finding_category == FindingCategory.ADVISORY and f.rule_id == "ENG-MEC-002" for f in bad_rep.findings)


def test_z3_conflict_core_shrinking_and_isolated_counterfactual_boundaries() -> None:
    # Mutually incompatible linear min/max bounds hidden among satisfiable constraints
    r_min = _tech_req("rated_flow", "240", "m3/h", pump_id="p-z3", op=ComparisonOperator.GTE)
    r_max = _tech_req("rated_flow", "160", "m3/h", pump_id="p-z3", op=ComparisonOperator.LTE)
    r_ok1 = _tech_req("motor_power", "75", "kW", pump_id="p-z3", cat=RequirementCategory.DRIVER_ELECTRICAL)
    r_ok2 = _tech_req("efficiency", "80", "%", pump_id="p-z3")

    constraints = compile_scope_constraints(
        scope_id="p-z3",
        technical_requirements=[r_min, r_max, r_ok1, r_ok2],
    )
    core = analyze_conflict_core(scope_id="p-z3", constraints=constraints, shrink_to_subset_minimal=True)
    assert core.is_satisfiable is False
    assert core.minimality_kind == CoreMinimalityKind.SUBSET_MINIMAL_CONFLICT
    assert len(core.conflicting_assertion_ids) == 2
    assert set(core.conflicting_requirement_ids) == {r_min.requirement_id, r_max.requirement_id}

    # Counterfactual isolation & boundary computation (Q_max & H_max)
    pump = PumpEntityModel(pump_id="p-cf", tender_id="pack-p7", equipment_tags=["P-CF1"])
    orig_motor = _tech_req("motor_power", "22", "kW", pump_id="p-cf", cat=RequirementCategory.DRIVER_ELECTRICAL)
    base_reqs = [
        _tech_req("rated_flow", "180", "m3/h", pump_id="p-cf"),
        _tech_req("differential_head", "50", "m", pump_id="p-cf"),
        _tech_req("fluid_density", "1000", "kg/m3", pump_id="p-cf", cat=RequirementCategory.FLUID_PROPERTIES),
        _tech_req("efficiency", "75", "%", pump_id="p-cf"),
        orig_motor,
    ]
    base_rep = run_engineering_validation(
        tender_id="pack-p7",
        pumps=[pump],
        quantities_by_pump={},
        technical_requirements=base_reqs,
        use_cache=False,
    )
    assert base_rep.definite_contradictions_count >= 1

    cf = simulate_counterfactual_scenario(
        tender_id="pack-p7",
        pump=pump,
        base_requirements=base_reqs,
        base_reconciled_qty=None,
        base_findings=base_rep.findings,
        request=CounterfactualRequest(pump_id="p-cf", motor_power_kw=Decimal("45")),
    )
    assert cf.simulation.origin_kind == DataOriginKind.HYPOTHETICAL_SIMULATION
    assert cf.solver_satisfiable is True
    assert len(cf.simulation.conflicts_resolved) >= 1
    assert cf.max_flow_at_fixed_head_and_power_m3h is not None and cf.max_flow_at_fixed_head_and_power_m3h > Decimal("240")
    assert cf.max_head_at_fixed_flow_and_power_m is not None and cf.max_head_at_fixed_flow_and_power_m > Decimal("65")
    # Original tender requirement remains UNTOUCHED!
    assert orig_motor.original_value == "22"


def test_end_to_end_phase7_api_engineering_report_and_counterfactual(tmp_path: Path) -> None:
    db_path = tmp_path / "phase7.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    settings = Settings(
        _env_file=None,
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
    )
    app = create_app(settings)

    pdf_path = tmp_path / "physics_conflict_pack.pdf"
    pdoc = pymupdf.open()
    pg = pdoc.new_page()
    pg.insert_text(
        (40, 60),
        "PUMP DATASHEET P-505\n"
        "Pump P-505 Rated Flow: 360 m3/h.\n"
        "Pump P-505 Total Dynamic Head: 80 m.\n"
        "Pump P-505 Fluid Density: 1000 kg/m3.\n"
        "Pump P-505 Efficiency: 80 %.\n"
        "Pump P-505 Motor Power: 55 kW.",
        fontsize=10,
    )
    pdoc.save(str(pdf_path))
    pdoc.close()

    with TestClient(app) as client:
        tender = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 7 Physics Contradiction Pack", "processing_profile": "balanced"},
        ).json()
        tender_id = tender["id"]

        up = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            data={"document_role": "technical_spec"},
            files={"file": ("physics_conflict_pack.pdf", pdf_path.read_bytes(), "application/pdf")},
        )
        assert up.status_code == 201

        job = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "trigger_type": "initial", "execution_mode": "run_extraction"},
        )
        assert job.status_code == 202

        eng_rep = client.get(f"/api/v1/tenders/{tender_id}/engineering/report")
        assert eng_rep.status_code == 200
        ej = eng_rep.json()
        assert ej["origin_kind"] == "derived_engineering_calculation"
        assert ej["definite_contradictions_count"] >= 1  # ~98.07 kW shaft power > 55 kW motor!
        assert any(f["finding_type"] == "engineering_contradiction" for f in ej["findings"])

        # Run counterfactual upgrade to 132 kW -> becomes feasible WITHOUT modifying original DB requirements!
        cf_res = client.post(
            f"/api/v1/tenders/{tender_id}/engineering/counterfactual",
            json={"scenario_name": "Upgrade motor to 132 kW", "motor_power_kw": 132},
        )
        assert cf_res.status_code == 200
        cfj = cf_res.json()
        assert cfj["origin_kind"] == "hypothetical_simulation"
        assert cfj["solver_satisfiable"] is True
        assert Decimal(cfj["required_shaft_power_kw"]) < Decimal("100")

        # Verify persisted original tender facts remain unchanged (still 55 kW!)
        reqs = client.get(f"/api/v1/tenders/{tender_id}/requirements?parameter_key=motor_power").json()
        assert reqs["items"][0]["original_value"] == "55"
