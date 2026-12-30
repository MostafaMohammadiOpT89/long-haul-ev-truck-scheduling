"""Load matrices from an instance's own dataset, independent of the current directory."""
from math import isclose
from pathlib import Path
from common import arcs, csv_reader
from main_parameter_settings import SPEED_KMH


def travel_time_hours(origin, destination):
    """Read a leg and check that both matrices use the configured speed.

    Energy use and charging-station positions depend on distance. A different
    speed applied to old travel times would silently change the route length.
    """
    hours = float(origin.times[destination])
    km = float(origin.distances[destination])
    if not isclose(hours * SPEED_KMH, km, abs_tol=1e-6):
        raise ValueError(f"Travel time and distance for {origin.name} to {destination} "
                         f"are inconsistent with SPEED_KMH={SPEED_KMH:g}. "
                         "Check the dataset and speed setting.")
    return hours


def load_city_arcs(instance_path):
    instance = Path(instance_path).resolve()
    distance = instance.with_name(instance.stem + "_DistanceMatrix.csv")
    travel_time = instance.with_name(instance.stem + "_TimeMatrix.csv")
    if not distance.is_file() or not travel_time.is_file():
        distance = instance.parent.parent / "Master_DistanceMatrix.csv"
        travel_time = instance.parent.parent / "Master_TimeMatrix.csv"
    if not distance.is_file() or not travel_time.is_file():
        raise FileNotFoundError(f"Missing instance and dataset master matrices for {instance}")
    return arcs.cityArcs.createArcs(csv_reader.CSVreader(str(distance)), csv_reader.CSVreader(str(travel_time)))
