"""Task-local InSpatio task configuration for the public object packages.

The upstream InSpatio task configs use the `Capture_RI_*` SKU names from the reference asset bundle.  The public
object packages are published under anonymous `obj_*` IDs, so this subclass keeps the same task definition, layout,
randomization and evaluation success check while selecting the objects present in the staged workcell manifest.

Imported only inside the Isaac Sim station process, after the InSpatio source path and R2S2R_ASSET_ROOT are set.
"""
from isaaclab.utils import configclass
from r2s2r.simulators.isaac.assets.registry import list_objects
from r2s2r.tasks.pick_place_basket.task_cfg import PickPlaceBasketTrainCfg
from r2s2r.tasks.registry import register_task


@register_task("piper_pick_place_public")
@configclass
class PiperPickPlacePublicCfg(PickPlaceBasketTrainCfg):
    skus = tuple(list_objects())
