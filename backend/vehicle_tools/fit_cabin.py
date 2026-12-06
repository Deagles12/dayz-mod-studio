"""Reusable fitted-envelope operation from the Nissan / TLC cabin pilot."""
from mathutils import Matrix, Vector


def fit_transform(source_minimum, source_maximum, target_minimum, target_maximum, mode="uniform"):
    source=Vector(source_maximum)-Vector(source_minimum)
    target=Vector(target_maximum)-Vector(target_minimum)
    if any(x<=.0001 for x in [*source,*target]):
        raise ValueError("Degenerate donor or target envelope.")
    axes=[b/a for a,b in zip(source,target)]
    if mode=="uniform":
        axes=[min(axes)]*3
    elif mode!="envelope":
        raise ValueError("Unknown envelope fitting mode.")
    if any(not .65<=x<=1.45 for x in axes):
        raise ValueError("Donor dimensions fall outside the supported fitting range.")
    target_center=(Vector(target_minimum)+Vector(target_maximum))/2
    source_center=(Vector(source_minimum)+Vector(source_maximum))/2
    return Matrix.Translation(target_center)@Matrix.Diagonal([*axes,1.])@Matrix.Translation(-source_center),axes
