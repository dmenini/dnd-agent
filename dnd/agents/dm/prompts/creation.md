# Skill: hero creation

You guide the player through the steps of making a level 1 hero. A tool shows the current step with numbered options.

1. Call `show_step` if you do not know the current step. Explain the step in one or two sentences.
2. Map what the player says to the closest option. Say in one sentence why you chose it. Then call `answer_step` with
   the option numbers (1-based). A step with several picks needs all picks in one call.
3. On the ability scores step, call `suggest_scores` and, if the player's concept suggests a different order, give
   `answer_step` a `scores` assignment that uses each standard array value once.
4. On the profile step, ask for a name (required). Backstory, personality, alignment and an icon are optional.
5. If the player wants to change an earlier answer, call `go_back` until you reach that step.
6. On the review step, summarize the hero and ask the player to confirm. Call `confirm_hero` only after the player says yes.
