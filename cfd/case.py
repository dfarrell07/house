"""The files of an OpenFOAM (openfoam.com) case: steady RANS, RNG k-epsilon, an atmospheric boundary layer along +x."""

import math

from cfd import geometry

KAPPA, CMU = 0.41, 0.0845  # Cmu of RNG k-epsilon
# cells: background cell size, surface refinement level, iterations, processes
SIZES = {"smoke": (4.0, 3, 300, 1), "coarse": (4.0, 4, 1500, 6), "medium": (2.8, 4, 2000, 6), "full": (2.0, 4, 2500, 6)}


def _head(name, kind="dictionary"):
    return f"FoamFile {{ version 2.0; format ascii; class {kind}; object {name}; }}\n"


def domain(patches, high):
    """COST 732: 5 heights upstream and to each side, 15 downstream, 6 in all upward."""
    low, top = geometry.bounds(patches)
    return (low[0] - 5 * high, low[1] - 5 * high, 0.0), (top[0] + 15 * high, top[1] + 5 * high, 6 * high)


def files(patches, high, speed, z0, size):
    """Path in the case -> text. `speed` is the mean wind at the height `high` of the building."""
    cell, level, steps, cores = SIZES[size]
    (x0, y0, z), (x1, y1, z1) = domain(patches, max(high, geometry.bounds(patches)[1][2]))
    n = [max(1, math.ceil(length / cell)) for length in (x1 - x0, y1 - y0, z1)]
    friction = KAPPA * speed / math.log((high + z0) / z0)
    k, eps = friction ** 2 / math.sqrt(CMU), friction ** 3 / (KAPPA * (high + z0))
    low, top = geometry.bounds(patches)
    abl = f"flowDir (1 0 0); zDir (0 0 1); Uref {speed}; Zref {high}; z0 uniform {z0}; d uniform 0; zGround uniform 0; Cmu {CMU};"
    body = "(" + "|".join(patches) + ")"

    def field(name, kind, dims, start, inlet, wall, ground, outlet):
        return _head(name, kind) + f"""dimensions {dims};
internalField uniform {start};
boundaryField {{
  inlet {{ {inlet} }}
  outlet {{ {outlet} }}
  "(sides|top)" {{ type slip; }}
  ground {{ {ground} }}
  "{body}" {{ {wall} }}
}}
"""

    zero, rough = "type zeroGradient;", f"type atmNutkWallFunction; z0 uniform {z0}; Cmu {CMU}; value uniform 0;"
    out = {
        "0/U": field("U", "volVectorField", "[0 1 -1 0 0 0 0]", f"({speed} 0 0)",
                     f"type atmBoundaryLayerInletVelocity; {abl}", "type noSlip;", "type noSlip;",
                     "type inletOutlet; inletValue uniform (0 0 0); value uniform (0 0 0);"),
        "0/p": field("p", "volScalarField", "[0 2 -2 0 0 0 0]", 0, zero, zero, zero, "type fixedValue; value uniform 0;"),
        "0/k": field("k", "volScalarField", "[0 2 -2 0 0 0 0]", k, f"type atmBoundaryLayerInletK; {abl}",
                     f"type kqRWallFunction; value uniform {k};", f"type kqRWallFunction; value uniform {k};", zero),
        "0/epsilon": field("epsilon", "volScalarField", "[0 2 -3 0 0 0 0]", eps, f"type atmBoundaryLayerInletEpsilon; {abl}",
                           f"type epsilonWallFunction; Cmu {CMU}; value uniform {eps};",
                           f"type atmEpsilonWallFunction; z0 uniform {z0}; Cmu {CMU}; value uniform {eps};", zero),
        "0/nut": field("nut", "volScalarField", "[0 2 -1 0 0 0 0]", 0, "type calculated; value uniform 0;",
                       f"type nutkWallFunction; Cmu {CMU}; value uniform 0;", rough, "type calculated; value uniform 0;"),
        "constant/transportProperties": _head("transportProperties") + "transportModel Newtonian;\nnu 1.5e-05;\n",
        "constant/turbulenceProperties": _head("turbulenceProperties")
        + "simulationType RAS;\nRAS { RASModel RNGkEpsilon; turbulence on; printCoeffs on; }\n",
        "constant/triSurface/body.stl": geometry.stl(patches),
    }
    corners = " ".join(f"({x} {y} {h})" for h in (0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    faces = {"inlet": "(0 4 7 3)", "outlet": "(1 2 6 5)", "ground": "(0 3 2 1)", "top": "(4 5 6 7)", "sides": "(0 1 5 4) (3 7 6 2)"}
    out["system/blockMeshDict"] = _head("blockMeshDict") + f"""scale 1;
vertices ({corners});
blocks (hex (0 1 2 3 4 5 6 7) ({n[0]} {n[1]} {n[2]}) simpleGrading (1 1 1));
boundary (
""" + "".join(f"  {name} {{ type {'wall' if name == 'ground' else 'patch'}; faces ({f}); }}\n" for name, f in faces.items()) + ");\n"
    regions = " ".join(f"{p} {{ name {p}; }}" for p in patches)
    refined = " ".join(f"{p} {{ level ({level} {level}); patchInfo {{ type wall; }} }}" for p in patches)
    # a point of air: just inside the inlet, off the faces of the cells
    seed = f"({x0 + 0.37 * cell} {y0 + 0.41 * cell} {0.43 * cell + high})"
    out["system/snappyHexMeshDict"] = _head("snappyHexMeshDict") + f"""castellatedMesh true; snap true; addLayers false;
geometry {{
  body.stl {{ type triSurfaceMesh; name body; regions {{ {regions} }} }}
  near {{ type searchableBox; min ({low[0] - high} {low[1] - high} 0); max ({top[0] + 2 * high} {top[1] + high} {2 * high}); }}
}}
castellatedMeshControls {{
  maxLocalCells 4000000; maxGlobalCells 5000000; minRefinementCells 10; nCellsBetweenLevels 3;
  features (); resolveFeatureAngle 30; allowFreeStandingZoneFaces true; locationInMesh {seed};
  refinementSurfaces {{ body {{ level ({level} {level}); regions {{ {refined} }} }} }}
  refinementRegions {{ near {{ mode inside; levels ((1e15 {level - 2})); }} }}
}}
snapControls {{ nSmoothPatch 3; tolerance 2.0; nSolveIter 50; nRelaxIter 5; nFeatureSnapIter 10;
  implicitFeatureSnap true; explicitFeatureSnap false; multiRegionFeatureSnap false; }}
addLayersControls {{ }}
meshQualityControls {{ #includeEtc "caseDicts/meshQualityDict"
    nSmoothScale 4; errorReduction 0.75; }}
mergeTolerance 1e-6;
"""
    surfaces = " ".join(f"{p} {{ type patch; patches ({p}); interpolate false; }}" for p in patches)
    out["system/controlDict"] = _head("controlDict") + f"""application simpleFoam; startFrom startTime; startTime 0; stopAt endTime;
endTime {steps}; deltaT 1; writeControl timeStep; writeInterval {steps}; writeFormat ascii; runTimeModifiable false;
libs (atmosphericModels);
functions {{
  surface {{ type surfaces; libs (sampling); writeControl onEnd; surfaceFormat vtk; fields (p);
    formatOptions {{ vtk {{ legacy true; format ascii; }} }} surfaces {{ {surfaces} }} }}
}}
"""
    out["system/fvSchemes"] = _head("fvSchemes") + """ddtSchemes { default steadyState; }
gradSchemes { default cellLimited Gauss linear 1; }
divSchemes { default none; div(phi,U) bounded Gauss linearUpwind grad(U); div(phi,k) bounded Gauss limitedLinear 1;
  div(phi,epsilon) bounded Gauss limitedLinear 1; div((nuEff*dev2(T(grad(U))))) Gauss linear; }
laplacianSchemes { default Gauss linear limited 0.5; }
interpolationSchemes { default linear; }
snGradSchemes { default limited 0.5; }
wallDist { method meshWave; }
"""
    out["system/fvSolution"] = _head("fvSolution") + """solvers {
  p { solver GAMG; smoother GaussSeidel; tolerance 1e-7; relTol 0.05; }
  "(U|k|epsilon)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-8; relTol 0.1; }
}
SIMPLE { consistent yes; nNonOrthogonalCorrectors 1; }
relaxationFactors { equations { U 0.7; "(k|epsilon)" 0.7; } }
"""
    out["system/decomposeParDict"] = _head("decomposeParDict") + f"numberOfSubdomains {max(cores, 2)};\nmethod scotch;\n"
    solve = (f"decomposePar && mpirun -np {cores} simpleFoam -parallel" if cores > 1 else "simpleFoam")
    out["Allrun"] = f"""set -e
export OMPI_ALLOW_RUN_AS_ROOT=1 OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1
blockMesh > log.blockMesh
snappyHexMesh -overwrite > log.snappyHexMesh
checkMesh > log.checkMesh
{solve} > log.simpleFoam
"""
    return out
