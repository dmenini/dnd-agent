/**
 * Every fixed text the player reads in the client. Names that come from the
 * server (creatures, actions, conditions) are not here. To translate the
 * client later, replace this module with a lookup that keeps the same shape.
 */
export const STRINGS = {
  tableTitle: 'Tactical table',
  skipEffects: 'Skip',
  hint: 'Choose an action below, or press its number',
  summonUnsupported:
    'Your summon can act, but the browser client cannot command it yet. Use the terminal client, or end your turn.',
  round: (round: number) => `Round ${round}`,
  someone: 'Someone',
  buttons: {
    endTurn: 'End turn',
    newFight: 'New fight',
    send: 'Send'
  },
  keys: {
    endTurn: 'E',
    enter: 'Enter',
    escape: 'Esc'
  },
  chat: {
    ignored: 'Not your turn yet'
  },
  input: {
    placeholder: 'Say or do something… ( / )',
    label: 'Say or do something',
    thinking: 'The Dungeon Master is thinking…'
  },
  sound: {
    on: 'Sound on',
    off: 'Sound off',
    credits: 'Sound credits'
  },
  status: {
    connecting: 'Connecting to the table…',
    reconnecting: 'Reconnecting to the table…'
  },
  banner: {
    yourTurn: (name: string) => `${name}, your turn`,
    yourReaction: (name: string) => `${name}, your reaction`,
    isActing: (name: string) => `${name} is acting`,
    waiting: 'Waiting for the table',
    reactionHint: 'Choose a reaction or skip',
    casting: (spell: string, slot: number | null) =>
      slot === null ? `Casting ${spell}` : `Casting ${spell} at level ${slot}`,
    victory: 'Victory',
    defeat: 'Defeat',
    breaksOff: 'The fight breaks off'
  },
  economy: {
    action: 'Action',
    bonusAction: 'Bonus action',
    reaction: 'Reaction',
    movementLeft: (feet: number) => `${feet} ft`
  },
  sheet: {
    armorClass: 'AC',
    hitPoints: 'HP',
    noConditions: 'No conditions',
    slotLevel: (level: number) =>
      ['', '1st', '2nd', '3rd'][level] ?? `${level}th`
  },
  health: {
    unhurt: 'unhurt',
    hurt: 'hurt',
    bloodied: 'bloodied',
    near_death: 'near death',
    down: 'down'
  },
  chips: {
    attackPrefix: 'Attack with ',
    actions: 'Actions',
    spells: 'Spells',
    other: 'Other'
  },
  tray: {
    back: 'Back',
    cancel: 'Cancel',
    cast: (name: string) => `Cast ${name}`,
    attack: (name: string) => `Attack ${name}`,
    pickSlot: 'Pick a slot',
    pickTarget: 'Pick a target',
    pickUpTo: (count: number) =>
      count === 1 ? 'Pick a target' : `Pick up to ${count} targets`,
    pickCondition: 'Pick a condition',
    whichCondition: 'Which condition does it remove?',
    pickMore: (count: number) =>
      count === 1 ? 'Pick 1 more dart' : `Pick ${count} more darts`,
    aimHint: 'Click the map to aim',
    whichSlot: 'Which slot do you spend?',
    removePick: (label: string) => `Remove ${label}`,
    steps: {
      slot: 'Slot',
      target: 'Target',
      targets: 'Targets',
      aim: 'Aim',
      aimSet: 'Aim set',
      cast: 'Cast',
      attack: 'Attack',
      level: (level: number) => `Level ${level}`,
      targetOf: (name: string) => `Target ${name}`,
      targetsOf: (picked: number, count: number) =>
        `Targets ${picked} of ${count}`,
      targetsUpTo: (picked: number, count: number) =>
        `Targets ${picked}, up to ${count}`
    },
    facts: {
      cantrip: 'Cantrip',
      level: (level: number) => `Level ${level}`,
      area: (size: number, shape: string) => `${size} ft ${shape}`
    },
    slot: {
      level: (level: number) => `Level ${level}`,
      darts: (darts: number, left: number) => `${darts} darts, ${left} left`,
      targets: (count: number, left: number) =>
        count === 1
          ? `1 target, ${left} left`
          : `Up to ${count} targets, ${left} left`,
      left: (left: number) => `${left} left`,
      none: 'None left'
    },
    hints: {
      target: ['Click a foe to switch target', 'Esc goes back'],
      back: ['Esc goes back'],
      targetsDistinct: [
        'Click a creature to pick it',
        'Click a picked creature to drop it',
        'Esc goes back'
      ],
      targets: [
        'Click a foe to add a dart',
        'Right-click removes one',
        'Esc goes back'
      ],
      aim: [
        'Click the map to aim',
        'Click again or press Enter to cast',
        'Esc cancels'
      ],
      protect: 'Right-click an ally in the area to protect them'
    },
    sculpt: (used: number, max: number) => `Sculpt Spells ${used} of ${max}`
  },
  tooltip: {
    spell: 'Spell',
    attack: 'Attack',
    preview: 'Preview',
    slotsLeft: 'Slots left',
    cantrip: (school: string) => `${school} cantrip`,
    levelSchool: (tag: string, school: string) => `${tag}-level ${school}`,
    weapon: (kind: string) => `${kind} weapon`,
    fields: {
      cost: 'Cost',
      range: 'Range',
      area: 'Area',
      targets: 'Targets',
      damage: 'Damage',
      healing: 'Healing',
      toHit: 'To hit',
      reach: 'Reach',
      self: 'Self'
    },
    feet: (feet: number) => `${feet} ft`,
    targetCount: (count: number) =>
      count === 1 ? '1 target' : `${count} targets`,
    targetsUpTo: (count: number) => `Up to ${count} targets`
  },
  board: {
    lastSeen: (round: number) => `last seen in round ${round}`,
    outOfReach: 'Out of reach',
    outOfReachBy: (feet: number, reach: number) =>
      `Out of reach: ${feet} ft of ${reach}`,
    addDart: 'Click to add a dart',
    addPick: 'Click to pick',
    removePick: 'Click to remove',
    nothingToCure: 'Nothing to cure',
    wrongCreatureType: 'Not a valid target',
    pickTarget: 'Click to select',
    outOfRange: (feet: number, range: number) =>
      `Out of range: ${feet} ft of ${range}`,
    noLineOfSight: 'No line of sight',
    occupied: 'Occupied',
    clickToMove: 'click to move',
    provokes: (names: string) => `provokes ${names}`,
    endsNextTo: (names: string) => `ends next to ${names}`,
    selectFoe: (name: string) => `Click to select ${name}`,
    hints: [
      'Click a square to move',
      'Shift-click adds a waypoint',
      'Esc cancels'
    ]
  },
  chronicle: {
    moves: (name: string, feet: number) => `${name} moves ${feet} ft`,
    attacks: (
      attacker: string,
      target: string,
      roll: string,
      outcome: string
    ) => `${attacker} attacks ${target}: ${roll}${outcome}`,
    rollBoth: (total: number, armorClass: number) =>
      `${total} vs AC ${armorClass}, `,
    rollTotal: (total: number) => `rolls ${total}, `,
    rollArmorClass: (armorClass: number) => `AC ${armorClass}, `,
    criticalHit: 'critical hit',
    hit: 'hit',
    miss: 'miss',
    takesDamage: (name: string, amount: number, damageType: string) =>
      `${name} takes ${amount} ${damageType} damage`,
    regains: (name: string, amount: number) => `${name} regains ${amount} HP`,
    dies: (name: string) => `${name} dies`,
    goesDown: (name: string) => `${name} goes down`,
    deathSave: (name: string, roll: number) =>
      `${name} rolls a death save: ${roll}`,
    savingThrow: (name: string, difficulty: number, success: boolean) =>
      `${name} saves against DC ${difficulty}: ${success ? 'success' : 'fail'}`,
    conditionAdded: (name: string, condition: string) =>
      `${name} is ${condition}`,
    conditionRemoved: (name: string, condition: string) =>
      `${name} is no longer ${condition}`,
    usesAction: (name: string, action: string) => `${name} uses ${action}`,
    castsSpell: (name: string, spell: string, slot: number | null) =>
      slot === null
        ? `${name} casts ${spell}`
        : `${name} casts ${spell} (level ${slot})`,
    pushed: (name: string, by: string, feet: number) =>
      `${name} is pushed ${feet} ft by ${by}`,
    teleports: (name: string) => `${name} teleports`,
    teleportsTo: (name: string, x: number, y: number) =>
      `${name} teleports to ${x},${y}`,
    vanishes: (name: string) => `${name} vanishes`,
    appears: (name: string) => `${name} appears`,
    summons: (owner: string, summon: string, spell: string) =>
      `${owner} summons ${summon} with ${spell}`,
    summonEnds: (name: string) => `${name} vanishes`,
    fightEnds: 'The fight ends'
  }
} as const;
