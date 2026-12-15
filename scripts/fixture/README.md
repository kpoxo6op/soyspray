
Fixture identity uses two independent channels before any network installation:
provide `check-cluster-identity.py` either the existing private raw production
namespace UID file or a `sha256:` prefixed lowercase SHA-256 digest of its
canonical lowercase UUID with no newline. Obtain that reference outside the
fixture. `capture-fixture-identity.sh` captures the fixture namespace UID over
the provisioned, strictly pinned control-plane SSH connection, separately from
the kubeconfig being checked. Supply both files to the guarded installer. The
digest is only a comparison reference; never deliver production credentials or
kubeconfig to the hosted runner. Hosted delivery and real CNI acceptance remain
separate checks.
