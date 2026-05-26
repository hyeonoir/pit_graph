from pipelines.canonicalization import canonicalize


def test_canonicalization_maps_required_aliases():
    assert canonicalize("Nvidia") == "NVDA.US"
    assert canonicalize("NVIDIA Corporation") == "NVDA.US"
    assert canonicalize("Advanced Micro Devices") == "AMD.US"
    assert canonicalize("Taiwan Semiconductor Manufacturing") == "TSM.US"
    assert canonicalize("AWS") == "AMZN.US"
    assert canonicalize("Facebook") == "META.US"
