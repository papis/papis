from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, ClassVar

from papis.downloaders.fallback import FallbackDownloader

if TYPE_CHECKING:
    from papis.downloaders import Downloader


class HALDownloader(FallbackDownloader):
    """Retrieve documents from the `HAL <https://hal.science>`__ family of websites"""

    # NOTE: this only advertises subdomains maintained by CCSD
    # https://www.ccsd.cnrs.fr/2022/06/hal-archives-ouvertes-fr-va-devenir-hal-science/

    # TODO: a list of other domains seems to be available at
    # https://hal.science/browse/portal

    SUPPORTED_HAL_SCIENCE_SUBDOMAINS: ClassVar[tuple[str, ...]] = (
        "hal",
        r"shs\.hal",  # spell: disable
        r"theses\.hal",
        r"media\.hal",
    )

    SUPPORTED_ARCHIVES_OUVERTES_SUBDOMAINS: ClassVar[tuple[str, ...]] = (
        "hal",
        "halshs",
        "tel",
        "medihal",
        # other domains
        "hal-anr",
        "hal-bnf",
        "hal-cea",
        "hal-centralesupelec",
        "hal-cnam",
        "hal-cnrs",
    )

    def __init__(self, url: str) -> None:
        super().__init__(
            url,
            name="hal",
            expected_document_extension="pdf",
            priority=10,
        )

    @classmethod
    def match(cls, url: str) -> Downloader | None:
        subdomains = "|".join(cls.SUPPORTED_ARCHIVES_OUVERTES_SUBDOMAINS)
        if re.match(rf".*({subdomains})\.archives-ouvertes\.fr.*", url):
            return HALDownloader(url)

        subdomains = r"|".join(cls.SUPPORTED_HAL_SCIENCE_SUBDOMAINS)
        if re.match(rf".*//({subdomains})\.science.*", url):
            return HALDownloader(url)

        return None

    def get_data(self) -> dict[str, Any]:
        data = super().get_data()

        keywords = data.get("keywords")
        if keywords is not None:
            # FIXME: also add to `tags`?
            data["keywords"] = [kw.strip() for kw in keywords.split(";")]

        bib_type = data.get("type")
        if bib_type is not None and "thesis" in bib_type:
            data["institution"] = data["publisher"]

        return data

    def get_bibtex_url(self) -> str | None:
        if "pdf_url" in self.ctx.data:
            url = self.uri.replace("document", "bibtex")
            self.logger.debug("Using BibTeX URL: '%s'.", url)
            return url
        else:
            return None
