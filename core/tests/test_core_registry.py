"""Unit tests for private-registry behaviour, fully mocked.

These tests previously relied on a real ``DockerRegistryContainer`` (an
integration test that pushed/pulled images against a live ``registry:2``).
They now use a mocked Docker SDK (see ``registry_mocks.py``) so they run
offline and cover only the logic that ``testcontainers`` itself owns:

* logging in to a registry using credentials decoded from ``docker_auth_config``, and
* surfacing ``docker.errors.NotFound`` when an image is missing on pull.
"""

import pytest
from docker.errors import NotFound

from testcontainers.core.docker_client import DockerClient

from registry_mocks import make_auth_config, mock_docker_registry  # type: ignore[import-not-found]


def test_login_uses_docker_auth_config():
    """DockerClient logs in to the registry using ``docker_auth_config``."""
    registry_url = "localhost:5000"
    username = "user"
    password = "pass"
    auth_config = make_auth_config(registry_url, username, password)

    with mock_docker_registry(auth_config=auth_config) as mock_client:
        DockerClient()

    mock_client.login.assert_called_once_with(
        registry=registry_url,
        username=username,
        password=password,
    )


def test_no_login_without_auth_config():
    """DockerClient does not attempt a login when no auth config is set."""
    with mock_docker_registry() as mock_client:
        DockerClient()

    mock_client.login.assert_not_called()


@pytest.mark.parametrize(
    "image,tag,username,password",
    [
        ("nginx", "test", "user", "pass"),
        ("hello-world", "latest", "new_user", "new_pass"),
        ("alpine", "3.12", "user", "pass"),
    ],
)
def test_missing_on_private_registry_raises_not_found(image, tag, username, password):
    """A missing image on the private registry surfaces ``docker.errors.NotFound``."""
    registry_url = "localhost:5000"
    auth_config = make_auth_config(registry_url, username, password)

    with mock_docker_registry(missing_image=True, auth_config=auth_config) as mock_client:
        client = DockerClient()
        with pytest.raises(NotFound):
            client.create(f"{registry_url}/{image}:{tag}")

    full_image = f"{registry_url}/{image}:{tag}"
    mock_client.images.get.assert_called_once_with(full_image)
    mock_client.images.pull.assert_called_once_with(full_image)


@pytest.mark.parametrize(
    "image,tag,username,password",
    [
        ("nginx", "test", "user", "pass"),
        ("hello-world", "latest", "new_user", "new_pass"),
        ("alpine", "3.12", "user", "pass"),
    ],
)
def test_pull_from_private_registry_creates_container(image, tag, username, password):
    """An image absent locally is pulled from the private registry and created."""
    registry_url = "localhost:5000"
    auth_config = make_auth_config(registry_url, username, password)
    full_image = f"{registry_url}/{image}:{tag}"

    with mock_docker_registry(image_present_locally=False, auth_config=auth_config) as mock_client:
        client = DockerClient()
        container = client.create(full_image)

    # Auth config was honored at client init.
    mock_client.login.assert_called_once_with(registry=registry_url, username=username, password=password)
    # Image was not cached locally, so it must be pulled from the registry...
    mock_client.images.pull.assert_called_once_with(full_image)
    # ...and the container is then created from it.
    assert container is mock_client.containers.create.return_value
    assert mock_client.containers.create.call_args.args[0] == full_image


def test_image_present_locally_is_not_pulled():
    """A locally cached image is created without contacting the registry."""
    registry_url = "localhost:5000"
    auth_config = make_auth_config(registry_url, "user", "pass")
    full_image = f"{registry_url}/hello-world:test"

    with mock_docker_registry(auth_config=auth_config) as mock_client:
        client = DockerClient()
        client.create(full_image)

    mock_client.images.get.assert_called_once_with(full_image)
    mock_client.images.pull.assert_not_called()
    mock_client.containers.create.assert_called_once()
