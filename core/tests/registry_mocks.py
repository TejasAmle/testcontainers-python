"""Test helpers for exercising private-registry behaviour with a mocked Docker SDK.

Instead of provisioning a real ``registry:2`` container, these helpers build a
mocked :class:`docker.DockerClient` and patch the seams used by
:class:`testcontainers.core.docker_client.DockerClient`. Tests stay fully
offline while still covering the logic that ``testcontainers`` owns:

* logging in to a registry with credentials decoded from ``docker_auth_config``, and
* surfacing ``docker.errors.NotFound`` when an image is missing.

Reusable for any internal test that needs registry-auth behaviour without a
real container.
"""

import base64
import json
from contextlib import ExitStack, contextmanager
from typing import Iterator, Optional
from unittest.mock import MagicMock, patch

import docker
from docker.errors import ImageNotFound, NotFound

from testcontainers.core.docker_client import DockerClient


def make_auth_config(registry: str, username: str, password: str) -> str:
    """Build a ``docker_auth_config`` JSON string for *registry*."""
    creds = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("utf-8")
    return json.dumps({"auths": {registry: {"auth": creds}}})


def _build_mock_docker_client() -> MagicMock:
    """Construct a Docker SDK mock constrained to the surface we actually use.

    Using ``spec=docker.DockerClient`` keeps the mock honest: production code
    that calls a non-existent SDK method will raise ``AttributeError`` rather
    than silently returning a new ``MagicMock``.
    """
    mock_client = MagicMock(spec=docker.DockerClient)
    # ``DockerClient.__init__`` writes session headers via ``client.api.headers``.
    # ``api`` isn't on the public ``DockerClient`` spec, so attach it explicitly.
    mock_client.api = MagicMock()
    mock_client.api.headers = {}
    return mock_client


@contextmanager
def mock_docker_registry(
    *,
    missing_image: bool = False,
    image_present_locally: bool = True,
    auth_config: Optional[str] = None,
) -> Iterator[MagicMock]:
    """Patch the Docker SDK so ``DockerClient`` runs fully offline.

    Yields the mocked Docker client returned by ``docker.from_env`` so callers
    can assert on it (e.g. ``login``) or configure further side effects.

    :param missing_image: when ``True``, configure the client so an image is
        absent locally and reported missing on pull, causing
        :meth:`DockerClient.create` to raise ``docker.errors.NotFound``.
    :param image_present_locally: when ``False`` (and *missing_image* is
        ``False``), the image is absent locally but pulled successfully from the
        registry, mirroring a normal pull from a private registry.
    :param auth_config: an optional ``docker_auth_config`` JSON string (see
        :func:`make_auth_config`). When provided, it is applied for the duration
        of the context so ``DockerClient`` performs a registry login on init.
    """
    mock_client = _build_mock_docker_client()
    if missing_image:
        mock_client.images.get.side_effect = ImageNotFound("missing")
        mock_client.images.pull.side_effect = NotFound("missing")
    elif not image_present_locally:
        # Image is not cached locally, so ``create`` must pull it from the registry.
        mock_client.images.get.side_effect = ImageNotFound("not cached locally")

    with ExitStack() as stack:
        stack.enter_context(patch("testcontainers.core.docker_client.docker.from_env", return_value=mock_client))
        stack.enter_context(patch("testcontainers.core.docker_client.get_docker_host", return_value=None))
        stack.enter_context(patch.object(DockerClient, "find_host_network", return_value=None))
        stack.enter_context(patch("testcontainers.core.docker_client.get_docker_auth_config", return_value=auth_config))
        yield mock_client
