from app.domains.validation.vat import check_uk_vat, normalise


def test_normalise_strips_country_code_and_punctuation():
    assert normalise("GB 980 7806 84") == "980780684"
    assert normalise("gb-980780684") == "980780684"
    assert normalise(None) is None
    assert normalise("") is None


def test_valid_uk_vat_number_passes_checksum():
    assert check_uk_vat("GB980780684") is True
    assert check_uk_vat("980780684") is True
    assert check_uk_vat("GB 980 7806 84") is True


def test_mistyped_vat_number_fails_checksum():
    assert check_uk_vat("123456789") is False
    # Transposing two digits of a valid number must break it.
    assert check_uk_vat("GB980780648") is False


def test_branch_suffix_uses_first_nine_digits():
    assert check_uk_vat("GB980780684001") is True


def test_government_and_health_authority_formats_accepted():
    assert check_uk_vat("GBGD001") is True
    assert check_uk_vat("GBHA599") is True


def test_unrecognised_format_is_unverifiable_not_invalid():
    # An overseas number is not evidence of a problem, so it must not read
    # as a failure.
    assert check_uk_vat("DE123456789") is None
    assert check_uk_vat("not a vat number") is None
    assert check_uk_vat(None) is None
