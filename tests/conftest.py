import pytest

from truthlens.ml.predictor import Predictor
from truthlens.ml.training import train_basic_model


@pytest.fixture(scope="session")
def models_dir(tmp_path_factory):
    directory = tmp_path_factory.mktemp("models")
    train_basic_model(output_dir=directory)
    return directory


@pytest.fixture(scope="session")
def predictor(models_dir):
    return Predictor.from_store(models_dir)
