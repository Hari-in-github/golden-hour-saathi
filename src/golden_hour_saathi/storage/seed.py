from __future__ import annotations

from datetime import timedelta

from golden_hour_saathi.domain.models import (
    AccidentCase,
    AuditEvent,
    ClaimPack,
    FunnelStage,
    GoodSamaritanReward,
    HospitalInfo,
    LanguageCode,
    PatientInfo,
    PoliceRecord,
    RoleAgent,
    TreatmentLedger,
    utc_now,
)


def build_seed_cases() -> list[AccidentCase]:
    now = utc_now()

    city_hospital = HospitalInfo(
        hospital_id="HOSP-LKO-01",
        name="City Trauma & PM-RAHAT Hospital",
        district="Lucknow",
        city="Lucknow",
        address="NH-44 Bypass Sector 4, Lucknow",
        lat=26.8467,
        lng=80.9462,
        distance_km=2.8,
        eta_minutes=6,
        is_pm_rahat_designated=True,
        trauma_level="Level 1 Trauma",
        phone="+91-522-2610112",
        pre_alerted_at=now - timedelta(minutes=52),
    )

    apex_hospital = HospitalInfo(
        hospital_id="HOSP-LKO-02",
        name="KGMU Trauma Centre",
        district="Lucknow",
        city="Lucknow",
        address="Chowk, Lucknow",
        lat=26.8689,
        lng=80.9165,
        distance_km=5.4,
        eta_minutes=14,
        is_pm_rahat_designated=True,
        trauma_level="Level 1 Trauma",
        phone="+91-522-2257540",
        pre_alerted_at=now - timedelta(hours=40),
    )

    cases: list[AccidentCase] = [
        # Flagship live case matching Slide 6 wireframe
        AccidentCase(
            case_id="CASE-TX-0098",
            district="Lucknow",
            created_at=now - timedelta(minutes=48),
            crash_time=now - timedelta(minutes=56),
            stage=FunnelStage.CASE_REGISTERED,
            caller_language=LanguageCode.HINGLISH,
            emergency_112_connected=True,
            patient=PatientInfo(
                name="Ramesh Kumar",
                identity_status="identified",
                age=35,
                gender="Male",
                injury_summary="Bike crash on NH-44; leg laceration & suspected fracture, conscious on arrival",
                crash_location="NH-44 Km 18 near Shaheed Path",
                highway_or_road="NH-44",
                vehicle_type="Two-wheeler",
                is_hit_and_run=False,
                has_pmjay=True,
                family_phone="+91-9876543210",
                family_language=LanguageCode.TAMIL,
            ),
            hospital=city_hospital,
            police=PoliceRecord(
                station_name="Station 14",
                officer_name="SI Vikram Singh",
                officer_phone="+91-522-2614014",
                edar_id="EDAR-LKO-2026-0098",
                edar_sent_at=now - timedelta(minutes=48),
                confirmation_window_hours=24,
            ),
            treatment=TreatmentLedger(
                pm_rahat_tx_id="TX-0098",
                registered_at=now - timedelta(minutes=48),
                admitted_at=now - timedelta(minutes=42),
                spend_inr=18_400,
                no_deposit_notified_family=True,
                no_deposit_notified_billing=True,
                family_notice_language=LanguageCode.TAMIL,
                handed_off_to_doctor=True,
                doctor_name="Dr. Ananya Rao",
            ),
            good_samaritan=GoodSamaritanReward(
                bystander_name="Arjun Verma",
                bystander_phone="+91-9811100222",
                hospital_certificate_id="CERT-HOSP-0098",
                status="pending_certs",
            ),
            audit_log=[
                AuditEvent(
                    event_id="EVT-0098-1",
                    case_id="CASE-TX-0098",
                    timestamp=now - timedelta(minutes=55),
                    actor_role=RoleAgent.BYSTANDER,
                    action="first_aid_and_hospital_alert",
                    detail="Guided direct bleeding pressure; alerted 112 and City Trauma & PM-RAHAT Hospital (6 min away).",
                    confirmed_by_human=True,
                    latency_ms=680.0,
                    citations=["Approved Trauma First-Aid Protocol §1-§2", "MV Act §134A & MoRTH Good Samaritan Rules 2020"],
                ),
                AuditEvent(
                    event_id="EVT-0098-2",
                    case_id="CASE-TX-0098",
                    timestamp=now - timedelta(minutes=48),
                    actor_role=RoleAgent.DESK_COPILOT,
                    action="open_pm_rahat_and_edar",
                    detail="Opened TMS 2.0 TX-0098, sent eDAR EDAR-LKO-2026-0098 to Station 14, notified family in Tamil: no deposit.",
                    confirmed_by_human=True,
                    latency_ms=740.0,
                    citations=["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)", "TMS 2.0 – eDAR SOP §5.1-§5.4"],
                ),
            ],
            audio_minutes_used=3.2,
            estimated_cost_inr=4.64,
        ),
    ]

    # Station 14 near-timeout cases: declared life-threatening by the hospital, so a 48 h window (44-47 h elapsed)
    s14_names = {1: "Suresh Yadav", 2: "Unidentified patient", 3: "Mohd. Imran", 4: "Pooja Verma"}
    for idx in range(1, 5):
        elapsed_h = 43 + idx  # 44, 45, 46, 47 hours ago
        cid = f"CASE-LKO-10{idx}"
        cases.append(
            AccidentCase(
                case_id=cid,
                district="Lucknow",
                created_at=now - timedelta(hours=elapsed_h),
                crash_time=now - timedelta(hours=elapsed_h, minutes=20),
                stage=FunnelStage.CASE_REGISTERED,
                caller_language=LanguageCode.HINDI,
                emergency_112_connected=True,
                patient=PatientInfo(
                    name=s14_names[idx],
                    identity_status="unidentified" if idx == 2 else "identified",
                    age_is_estimate=(idx == 2),
                    age=28 + idx * 4,
                    gender="Male" if idx % 2 else "Female",
                    injury_summary="Highway collision trauma; stabilized under PM-RAHAT",
                    crash_location=f"NH-44 Km {20 + idx}",
                    highway_or_road="NH-44",
                    vehicle_type="Car" if idx % 2 else "Two-wheeler",
                    is_hit_and_run=(idx == 2),
                    family_language=LanguageCode.HINDI,
                ),
                hospital=apex_hospital,
                police=PoliceRecord(
                    station_name="Station 14",
                    officer_name="SI Vikram Singh",
                    officer_phone="+91-522-2614014",
                    edar_id=f"EDAR-LKO-2026-10{idx}",
                    edar_sent_at=now - timedelta(hours=elapsed_h),
                    confirmation_window_hours=48,
                ),
                treatment=TreatmentLedger(
                    pm_rahat_tx_id=f"TX-10{idx}",
                    registered_at=now - timedelta(hours=elapsed_h),
                    admitted_at=now - timedelta(hours=elapsed_h) + timedelta(minutes=28),
                    life_threatening=True,
                    life_threatening_declared_by="Hospital administrator, KGMU Trauma Centre",
                    spend_inr=42_000 + idx * 18_000,
                    no_deposit_notified_family=True,
                    no_deposit_notified_billing=True,
                    family_notice_language=LanguageCode.HINDI,
                    handed_off_to_doctor=True,
                ),
                audio_minutes_used=6.5,
                estimated_cost_inr=9.43,
            )
        )

    # Settled claims (complete funnel cases)
    settled_names = {1: "Anil Kumar", 2: "Vijay Singh", 3: "Rakesh Pal"}
    for idx in range(1, 4):
        days_ago = idx + 3
        cid = f"CASE-LKO-20{idx}"
        spend = 65_000 + idx * 20_000
        cases.append(
            AccidentCase(
                case_id=cid,
                district="Lucknow",
                created_at=now - timedelta(days=days_ago),
                crash_time=now - timedelta(days=days_ago, minutes=25),
                stage=FunnelStage.CLAIM_SETTLED,
                caller_language=LanguageCode.HINDI,
                emergency_112_connected=True,
                patient=PatientInfo(
                    name=settled_names[idx],
                    identity_status="identified",
                    age=32 + idx * 3,
                    gender="Male",
                    injury_summary="Ortho fracture & head laceration; discharged",
                    crash_location=f"Ring Road Sector {idx}",
                    highway_or_road="State Highway",
                    vehicle_type="Two-wheeler",
                    family_language=LanguageCode.HINDI,
                ),
                hospital=city_hospital,
                police=PoliceRecord(
                    station_name=f"Station {10 + idx}",
                    officer_name="Inspector Meena",
                    officer_phone="+91-522-2614099",
                    edar_id=f"EDAR-LKO-2026-20{idx}",
                    edar_sent_at=now - timedelta(days=days_ago),
                    confirmation_window_hours=24,
                    confirmed_at=now - timedelta(days=days_ago) + timedelta(hours=11),
                    spoken_confirmation_transcript="Haan, accident record verify ho gaya hai, confirm kar dijiye.",
                ),
                treatment=TreatmentLedger(
                    pm_rahat_tx_id=f"TX-20{idx}",
                    registered_at=now - timedelta(days=days_ago),
                    admitted_at=now - timedelta(days=days_ago) + timedelta(minutes=34),
                    spend_inr=spend,
                    no_deposit_notified_family=True,
                    no_deposit_notified_billing=True,
                    handed_off_to_doctor=True,
                ),
                claim=ClaimPack(
                    claim_id=f"CLM-20{idx}",
                    status="settled",
                    claimed_inr=spend,
                    approved_inr=min(spend, 150_000),
                    itemized_bills_attached=True,
                    discharge_summary_attached=True,
                    police_confirmation_attached=True,
                    submitted_at=now - timedelta(days=days_ago - 2),
                    settled_at=now - timedelta(days=1),
                    sha_reference_id=f"SHA-UP-990{idx}",
                ),
                audio_minutes_used=9.4,
                estimated_cost_inr=13.63,
            )
        )

    # Police-confirmed case awaiting claim submission (near ₹1.5L cap for Day-6 handover demo)
    cases.append(
        AccidentCase(
            case_id="CASE-LKO-301",
            district="Lucknow",
            created_at=now - timedelta(days=5, hours=12),
            crash_time=now - timedelta(days=5, hours=12, minutes=30),
            stage=FunnelStage.POLICE_CONFIRMED,
            caller_language=LanguageCode.TAMIL,
            emergency_112_connected=True,
            patient=PatientInfo(
                name="Karthik Subramanian",
                identity_status="identified",
                age=41,
                gender="Male",
                injury_summary="Polytrauma ICU; Day 6 approaching cap",
                crash_location="NH-44 Toll Plaza",
                highway_or_road="NH-44",
                vehicle_type="Car",
                is_hit_and_run=True,
                has_pmjay=True,
                family_phone="+91-9444011223",
                family_language=LanguageCode.TAMIL,
            ),
            hospital=apex_hospital,
            police=PoliceRecord(
                station_name="Station 12",
                officer_name="SI R. Yadav",
                officer_phone="+91-522-2614012",
                edar_id="EDAR-LKO-2026-301",
                edar_sent_at=now - timedelta(days=5, hours=11),
                confirmation_window_hours=24,
                confirmed_at=now - timedelta(days=5, hours=4),
                spoken_confirmation_transcript="Confirmed, hit-and-run eDAR verified.",
            ),
            treatment=TreatmentLedger(
                pm_rahat_tx_id="TX-301",
                registered_at=now - timedelta(days=5, hours=11),
                admitted_at=now - timedelta(days=5, hours=11, minutes=45),
                spend_inr=132_000,
                no_deposit_notified_family=True,
                no_deposit_notified_billing=True,
                family_notice_language=LanguageCode.TAMIL,
                handed_off_to_doctor=True,
                doctor_name="Dr. S. Mishra",
            ),
            claim=ClaimPack(
                status="draft",
                claimed_inr=132_000,
                itemized_bills_attached=True,
                discharge_summary_attached=False,
                police_confirmation_attached=True,
            ),
            audio_minutes_used=10.1,
            estimated_cost_inr=14.65,
        )
    )

    # Fresh crash reported (waiting for bystander/hospital admission)
    cases.append(
        AccidentCase(
            case_id="CASE-LKO-401",
            district="Lucknow",
            created_at=now - timedelta(minutes=12),
            crash_time=now - timedelta(minutes=14),
            stage=FunnelStage.CRASH_REPORTED,
            caller_language=LanguageCode.HINDI,
            emergency_112_connected=True,
            patient=PatientInfo(
                name="Unidentified patient",
                injury_summary="Highway bike skid; bleeding from arm",
                crash_location="NH-44 Sitapur Road",
                highway_or_road="NH-44",
                vehicle_type="Two-wheeler",
            ),
            hospital=city_hospital,
            audio_minutes_used=1.8,
            estimated_cost_inr=2.61,
        )
    )

    return cases
