"""
Authored gameplay paths to every ending of Cases 002–004 (Phase 9.1), shared by the tests and the
headless QA tools. Case 001's paths stay in tests/test_scenario_engine.py (Case001Tests.PATHS).

Each path is a list of choice ids played from the entry scene. tests/test_case_resolutions.py proves
every path reaches its ending, so these never drift from the scenario files.
"""

CASE_PATHS = {
    "case_002": {
        "end_002_route_closed": ["ch_002_logs", "ch_002_trace_token", "ch_002_token_to_owner", "ch_002_owner_to_warroom",
                                 "ch_002_review_settlement", "ch_002_hold_settlement", "ch_002_accuse_victor"],
        "end_002_settlement_ran": ["ch_002_logs", "ch_002_trace_token", "ch_002_token_to_owner", "ch_002_owner_to_warroom",
                                   "ch_002_review_settlement", "ch_002_release_settlement", "ch_002_accuse_victor"],
        "end_002_shaky_case": ["ch_002_logs", "ch_002_route_to_warroom", "ch_002_premature_accuse", "ch_002_accuse_victor"],
        "end_002_wrong_suspect": ["ch_002_merchant", "ch_002_merchant_to_warroom", "ch_002_premature_accuse", "ch_002_accuse_dev"],
        "end_002_cold_case": ["ch_002_logs", "ch_002_route_to_warroom", "ch_002_premature_accuse", "ch_002_hold_case"],
    },
    "case_003": {
        "end_003_still_hour_broken": ["ch_003_doctor", "ch_003_check_alibi", "ch_003_alibi_to_scheduler", "ch_003_check_clock",
                                      "ch_003_clock_to_admin", "ch_003_admin_to_warroom", "ch_003_restore", "ch_003_secure_trail",
                                      "ch_003_accuse_owen"],
        "end_003_trail_unrestored": ["ch_003_doctor", "ch_003_check_alibi", "ch_003_alibi_to_scheduler", "ch_003_check_clock",
                                     "ch_003_clock_to_admin", "ch_003_admin_to_warroom", "ch_003_restore", "ch_003_quick_reset",
                                     "ch_003_accuse_owen"],
        "end_003_shaky_case": ["ch_003_scheduler", "ch_003_scheduler_to_warroom", "ch_003_premature_accuse", "ch_003_accuse_owen"],
        "end_003_wrong_doctor": ["ch_003_doctor", "ch_003_doctor_to_warroom", "ch_003_premature_accuse", "ch_003_accuse_varma"],
        "end_003_cold_case": ["ch_003_scheduler", "ch_003_scheduler_to_warroom", "ch_003_premature_accuse", "ch_003_hold_case"],
    },
    "case_004": {
        "end_004_grid_restored": ["ch_004_ciso", "ch_004_syslog", "ch_004_examine_image", "ch_004_exam_to_vendor",
                                  "ch_004_vendor_to_warroom", "ch_004_warroom_ransom", "ch_004_ransom_to_warroom",
                                  "ch_004_warroom_attribution", "ch_004_attribution_to_warroom", "ch_004_plan_recovery",
                                  "ch_004_restore_clean", "ch_004_attribute_kestrel"],
        "end_004_ransom_paid": ["ch_004_ciso", "ch_004_syslog", "ch_004_examine_image", "ch_004_exam_to_vendor",
                                "ch_004_vendor_to_warroom", "ch_004_warroom_ransom", "ch_004_ransom_to_warroom",
                                "ch_004_warroom_attribution", "ch_004_attribution_to_warroom", "ch_004_plan_recovery",
                                "ch_004_pay_ransom", "ch_004_attribute_kestrel"],
        "end_004_recovery_incomplete": ["ch_004_ciso", "ch_004_syslog", "ch_004_examine_image", "ch_004_exam_to_vendor",
                                        "ch_004_vendor_to_warroom", "ch_004_warroom_ransom", "ch_004_ransom_to_warroom",
                                        "ch_004_warroom_attribution", "ch_004_attribution_to_warroom", "ch_004_plan_recovery",
                                        "ch_004_reflash_now", "ch_004_attribute_kestrel"],
        "end_004_thin_attribution": ["ch_004_ransom", "ch_004_ransom_to_warroom", "ch_004_premature_accuse", "ch_004_attribute_kestrel"],
        "end_004_wrong_engineer": ["ch_004_ciso", "ch_004_vendor", "ch_004_vendor_to_warroom", "ch_004_premature_accuse",
                                   "ch_004_accuse_tomas"],
        "end_004_cold_case": ["ch_004_ransom", "ch_004_ransom_to_warroom", "ch_004_premature_accuse", "ch_004_hold_case"],
    },
}

SUCCESS_ENDINGS = {
    "case_002": "end_002_route_closed",
    "case_003": "end_003_still_hour_broken",
    "case_004": "end_004_grid_restored",
}
COLD_ENDINGS = {"case_002": "end_002_cold_case", "case_003": "end_003_cold_case", "case_004": "end_004_cold_case"}
WRONG_ENDINGS = {"case_002": "end_002_wrong_suspect", "case_003": "end_003_wrong_doctor", "case_004": "end_004_wrong_engineer"}


def success_path(case_id):
    return list(CASE_PATHS[case_id][SUCCESS_ENDINGS[case_id]])


def cold_path(case_id):
    return list(CASE_PATHS[case_id][COLD_ENDINGS[case_id]])
