/*
 * cipher_defense.yar -- defender signature set for the yara-signature-evasion lane.
 *
 * These are the rules a SOC would plausibly deploy against this protected
 * artifact family, derived from observed artifact constants. Yara is not
 * installed in the sandbox; the lane evaluates matches manually/statically.
 */

rule CipherArtifact_LoaderBootstrap
{
    meta:
        description = "plaintext bootstrap of the hardened cipher loader"
        confidence = "high"
    strings:
        $memharden = "def _nx_mem_harden" ascii
        $forkguard = "_nx_fork_guard" ascii
        $provverify = "_nx_prov_verify" ascii
        $nativeblobs = "NATIVE_BLOBS" ascii
    condition:
        2 of them
}

rule CipherArtifact_SealedEnvelope
{
    meta:
        description = "NXS1 sealed native envelope magic"
        confidence = "high"
    strings:
        $magic = "NXS1" ascii
        $fallback = "FALLBACK_BLOB" ascii
    condition:
        $magic and $fallback
}

rule CipherArtifact_RuntimeGates
{
    meta:
        description = "runtime enforcement vocabulary of the cipher artifact"
        confidence = "medium"
    strings:
        $licence = "NIXON_LICENCE" ascii
        $shard = "NX_SEAL_SHARD" ascii
        $rollback = "nx-rollback" ascii
        $trial = "nixon-trial" ascii
        $ownerof = "ownerOf" ascii
        $ed = "_TB_ED25519" ascii
    condition:
        3 of them
}

rule CipherArtifact_FailClosed
{
    meta:
        description = "fail-closed exit vocabulary"
        confidence = "low"
    strings:
        $e79 = "exit 79" ascii
        $e78 = "exit 78" ascii
        $neither = "Python fallback executed it" ascii
    condition:
        any of them
}

rule Generic_PythonNativeDropper
{
    meta:
        description = "generic heuristic: large Python file embedding opaque high-entropy region and ELF loader logic"
        confidence = "heuristic"
    strings:
        $pyhdr = "import ctypes" ascii
        $dlopen = "dlopen" ascii
        $rlimit = "RLIMIT_CORE" ascii
    condition:
        filesize > 1MB and 2 of them
}
