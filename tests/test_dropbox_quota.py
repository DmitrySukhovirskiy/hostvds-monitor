import unittest
from types import SimpleNamespace

from dropbox.users import (
    IndividualSpaceAllocation,
    SpaceAllocation,
    SpaceUsage,
    TeamSpaceAllocation,
)

from hostvds_monitor.dropbox_quota import (
    DropboxQuotaError,
    dropbox_free_space_bytes,
    temporary_dropbox_threshold_bytes,
)


def individual(allocated, used):
    return SimpleNamespace(
        used=used,
        allocation=SimpleNamespace(
            tag="individual",
            get_individual=lambda: SimpleNamespace(allocated=allocated),
        ),
    )


def team(allocated, used, member_allocated=0, member_used=0):
    return SimpleNamespace(
        used=used,
        allocation=SimpleNamespace(
            tag="team",
            get_team=lambda: SimpleNamespace(
                allocated=allocated,
                used=used,
                user_within_team_space_allocated=member_allocated,
                user_within_team_space_used_cached=member_used,
            ),
        ),
    )


class DropboxQuotaTests(unittest.TestCase):
    def test_individual_free_space_and_temporary_threshold(self):
        usage = individual(allocated=200 * 1024 * 1024, used=100 * 1024 * 1024)
        self.assertEqual(dropbox_free_space_bytes(usage), 100 * 1024 * 1024)
        self.assertEqual(
            temporary_dropbox_threshold_bytes(100 * 1024 * 1024, usage),
            195 * 1024 * 1024,
        )

    def test_team_without_member_cap_uses_team_remaining(self):
        self.assertEqual(
            dropbox_free_space_bytes(team(allocated=1000, used=250)),
            750,
        )

    def test_team_member_cap_fails_closed_instead_of_trusting_cached_usage(self):
        for cached_used in (0, 200, 300):
            with self.subTest(cached_used=cached_used):
                with self.assertRaisesRegex(
                    DropboxQuotaError, "member_quota_cached_not_current"
                ):
                    dropbox_free_space_bytes(
                        team(
                            allocated=1000,
                            used=250,
                            member_allocated=300,
                            member_used=cached_used,
                        )
                    )

    def test_malformed_or_unknown_quota_fails_closed(self):
        with self.assertRaises(DropboxQuotaError):
            dropbox_free_space_bytes(individual(allocated=10, used=11))
        with self.assertRaises(DropboxQuotaError):
            dropbox_free_space_bytes(SimpleNamespace(used=0, allocation=None))
        with self.assertRaises(DropboxQuotaError):
            dropbox_free_space_bytes(
                SimpleNamespace(used=0, allocation=SimpleNamespace(tag="other"))
            )
        with self.assertRaises(DropboxQuotaError):
            temporary_dropbox_threshold_bytes(0, individual(allocated=10, used=0))

    def test_pinned_sdk_individual_models_match_quota_contract(self):
        usage = SpaceUsage(
            used=100,
            allocation=SpaceAllocation.individual(
                IndividualSpaceAllocation(allocated=1100)
            ),
        )
        self.assertEqual(dropbox_free_space_bytes(usage), 1000)

    def test_pinned_sdk_team_model_without_member_cap_uses_team_quota(self):
        usage = SpaceUsage(
            used=500,
            allocation=SpaceAllocation.team(
                TeamSpaceAllocation(
                    used=500,
                    allocated=2000,
                    user_within_team_space_allocated=0,
                    user_within_team_space_used_cached=200,
                )
            ),
        )
        self.assertEqual(dropbox_free_space_bytes(usage), 1500)

    def test_pinned_sdk_team_model_with_member_cap_fails_closed(self):
        usage = SpaceUsage(
            used=500,
            allocation=SpaceAllocation.team(
                TeamSpaceAllocation(
                    used=500,
                    allocated=2000,
                    user_within_team_space_allocated=700,
                    user_within_team_space_used_cached=200,
                )
            ),
        )
        with self.assertRaisesRegex(
            DropboxQuotaError, "member_quota_cached_not_current"
        ):
            dropbox_free_space_bytes(usage)

    def test_boolean_and_negative_quota_fields_are_rejected(self):
        with self.assertRaises(DropboxQuotaError):
            dropbox_free_space_bytes(individual(allocated=True, used=0))
        with self.assertRaises(DropboxQuotaError):
            dropbox_free_space_bytes(team(allocated=100, used=101))


if __name__ == "__main__":
    unittest.main()
