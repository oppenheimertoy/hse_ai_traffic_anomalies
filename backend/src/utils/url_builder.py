"""
Module contains realization of URLBuilder 
"""

from urllib import parse

from pydantic.networks import AnyUrl


class URLBuilder(AnyUrl):
    """
    URL builder for Minio and Airflow web server configuration
    """

    # possibly there is no way to use https for Airflow(?)
    allowed_schemes = {
        "http",
        "https",
    }
    __slots__ = ()

    @classmethod
    def build(cls, host: str, port: int, secure: bool = False) -> str:
        """
        Builds a URL with the given parameters

        Args:
            host (str): System server hostname
            port (int): System server port
            secure (bool): Whether to use HTTPS (default is False)

        Returns:
            str: Constructed URL
        """
        scheme = "https" if secure else "http"

        url = f"{scheme}://{host}:{port}"
        return url

    @classmethod
    def encode_special_characters(cls, raw_input: str) -> str:
        """
        Encodes raw string with special characters('@' or '/' for example),
        into byte form
        Args:
            input (str): raw string with special characters

        Returns:
            str: resulting encoded string
        """
        return parse.quote_plus(raw_input)
