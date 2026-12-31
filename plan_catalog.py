"""Share the runner's real item names and limits with the offline desktop UI."""
from biome_names import DEVELOPER_BIOMES, DRIVES, KNOWN_BIOMES, OFFERINGS
from desktop_config import BIOME_HOLDS
import event_actions as actions


def catalog():
    ordinary = list(BIOME_HOLDS)
    return dict(
        biomes=ordinary + sorted(KNOWN_BIOMES.difference(ordinary)),
        developerBiomes=sorted(DEVELOPER_BIOMES),
        drives=DRIVES,
        offerings={name: "NULL?" if name == "NULL" else row[1] for name, row in OFFERINGS.items()},
        potions=actions.POTIONS, recipes=actions.RECIPES,
        shops=actions.MERCHANT_PRODUCTS, currencies=actions.MERCHANT_CURRENCY,
        maxRows=actions.ORDER_LIMIT, maxCount=actions.COUNT_LIMIT, maxPop=actions.POP_LIMIT,
        maxPrice=actions.PRICE_LIMIT, maxLength=actions.RULE_LENGTH,
    )
