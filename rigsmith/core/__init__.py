from .skeleton import BoneInfo, Skeleton
from .naming import parse_name, classify
from .mapper import MapResult, REQUIRED, map_skeleton, role_group, detect_convention
from .secondary import GROUPS as SECONDARY_GROUPS, chains as secondary_chains, find_secondary
