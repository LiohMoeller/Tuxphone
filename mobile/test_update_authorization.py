import unittest
from update_authorization import allowed, local_owner

class TestUpdateAuthorization(unittest.TestCase):
    def test_forward_version_only(self):
        installed = 'ID=tuxphone\nIMAGE_VERSION="20261216211315"\n'
        self.assertTrue(allowed("20261216211316", installed))
        for candidate in ("20261216211315", "20261216211314", "", "latest", "123", "20261216211316;id"):
            self.assertFalse(allowed(candidate, installed))
    def test_missing_invalid_duplicate_installed_version(self):
        for content in ("", "VERSION_ID=20261216211315", "IMAGE_VERSION=unknown",
                        "IMAGE_VERSION=20261216211315\nIMAGE_VERSION=20261216211314"):
            self.assertFalse(allowed("20261216211316", content))

class TestLocalOwner(unittest.TestCase):
    uid = 60183
    valid = {"User": "60183", "Active": "yes", "Remote": "no", "Class": "user", "Seat": "seat0"}

    def check(self, *, pid="123", uid=None, cgroup=None, props=None, session="3"):
        uid = self.uid if uid is None else uid
        cgroup = cgroup or f"0::/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/tuxupdate-check.service"
        props = self.valid if props is None else props
        files = {"/proc/123/status": f"Uid:\t{uid}\t{uid}\t{uid}\t{uid}\n",
                 "/proc/123/cgroup": cgroup}
        def query(*args):
            if args[0] == "show-seat":
                return session
            return "\n".join(f"{k}={v}" for k, v in props.items())
        return local_owner(pid, self.uid, files.__getitem__, query)

    def test_owner_manager_active_local(self):
        self.assertTrue(self.check())

    def test_reject_other_users_remote_login_and_inactive_seat(self):
        self.assertFalse(self.check(uid=1000))
        self.assertFalse(self.check(cgroup="0::/user.slice/user-60183.slice/session-42.scope"))
        for k, v in (("Active", "no"), ("Remote", "yes"), ("User", "1000"),
                     ("Class", "greeter"), ("Seat", "seat1")):
            self.assertFalse(self.check(props={**self.valid, k: v}))
        self.assertFalse(self.check(session=""))
        self.assertFalse(self.check(pid="../../1"))
        self.assertFalse(self.check(pid="124"))


if __name__ == "__main__":
    unittest.main()
