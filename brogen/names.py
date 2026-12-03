"""Campaign and level names, drawn from the seed so the same seed always gets the same name."""

ADJECTIVES = ['Blazing', 'Thundering', 'Screaming', 'Righteous', 'Relentless', 'Unshaven', 'Furious', 'Atomic',
              'Burning', 'Savage', 'Midnight', 'Crimson', 'Iron', 'Raging', 'Howling', 'Unstoppable', 'Rusty',
              'Smoking', 'Golden', 'Vengeful', 'Molten', 'Bulletproof', 'Sleepless', 'Glorious', 'Reckless',
              'Turbo', 'Scorched', 'Wild', 'Grim', 'Explosive']
NOUNS = ['Eagle', 'Thunder', 'Freedom', 'Liberty', 'Justice', 'Bicep', 'Sunrise', 'Hammer', 'Mustache', 'Cobra',
         'Fury', 'Vengeance', 'Napalm', 'Bandana', 'Dynamite', 'Jackal', 'Tempest', 'Anvil', 'Machete', 'Payback',
         'Stampede', 'Shockwave', 'Grizzly', 'Rampage', 'Inferno', 'Uppercut', 'Barrage', 'Stallion', 'Wrath', 'Flex']
PLACES = {
    'Jungle': ['Jungle Outpost', 'Green Hell', 'Mosquito Ridge', 'Vine Valley', 'Monsoon Gulch', 'Hidden Bunker'],
    'Forest': ['Pine Stronghold', 'Timber Pass', 'Foggy Hollow', 'Wolf Ridge', 'Cold Creek', 'Logging Camp'],
    'City': ['Downtown', 'Factory Row', 'Dockyards', 'Rooftop Run', 'Power Plant', 'Checkpoint Zulu'],
    'Desert': ['Dune Sea', 'Oil Fields', 'Scorpion Canyon', 'Sunken Temple', 'Dust Bowl', 'Mirage Outpost'],
    'BurningJungle': ['Scorched Earth', 'Ash Valley', 'Firestorm Ridge', 'Smoking Ruins', 'Ember Trail', 'Burnt Camp'],
    'Hell': ['The Pit', 'Bone Fields', 'Brimstone Gate', 'River of Fire', 'Screaming Caves', 'Last Circle'],
    'America': ['Main Street', 'Capitol Hill', 'Liberty Plaza', 'Suburbia', 'Monument Row', 'Home Front'],
}


def campaign_name(rng):
    return 'Operation %s %s' % (rng.choice(ADJECTIVES), rng.choice(NOUNS))


def level_name(rng, theme):
    return rng.choice(PLACES.get(theme, PLACES['Jungle']))
