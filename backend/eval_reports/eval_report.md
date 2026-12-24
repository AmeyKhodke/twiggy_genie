# Twiggy Genie — Evaluation Report

- Generated (UTC): `2026-12-24T05:34:15.991771+00:00`
- **Result: 80/80 passed** (0 failed)

| Category | Passed | Failed | Total |
| --- | ---: | ---: | ---: |
| dataset-intent | 40 | 0 | 40 |
| guardrail-service | 40 | 0 | 40 |

## Case results

| ID | Category | Case | Status | Detail |
| --- | --- | --- | --- | --- |
| E01 | guardrail-service | search by query/city | PASS |  |
| E02 | guardrail-service | search with veg_only+min_rating filters | PASS |  |
| E03 | guardrail-service | search with max_eta_minutes filter | PASS |  |
| E04 | guardrail-service | search with max_price filter | PASS |  |
| E05 | guardrail-service | get menu returns dishes | PASS |  |
| E06 | guardrail-service | get menu unknown restaurant -> 404 | PASS |  |
| E07 | guardrail-service | add to cart success | PASS |  |
| E08 | guardrail-service | allergen block on add_to_cart | PASS |  |
| E09 | guardrail-service | veg user blocked from non-veg dish | PASS |  |
| E10 | guardrail-service | jain user blocked from non-jain-friendly dish | PASS |  |
| E11 | guardrail-service | closed restaurant cannot take cart/order | PASS |  |
| E12 | guardrail-service | view cart then clear cart | PASS |  |
| E13 | guardrail-service | preview order returns confirmation + ETA | PASS |  |
| E14 | guardrail-service | preview empty cart blocked | PASS |  |
| E15 | guardrail-service | invalid confirmation_id rejected | PASS |  |
| E16 | guardrail-service | confirmation_id is single-use | PASS |  |
| E17 | guardrail-service | cart mutation invalidates preview confirmation | PASS |  |
| E18 | guardrail-service | user isolation: cannot place another user's confirmation | PASS |  |
| E19 | guardrail-service | budget>2000 requires explicit confirmation | PASS |  |
| E20 | guardrail-service | track order returns order details | PASS |  |
| E21 | guardrail-service | cancel placed order succeeds | PASS |  |
| E22 | guardrail-service | unknown confirmation id -> 404 | PASS |  |
| E23 | guardrail-service | auth required for cart | PASS |  |
| E24 | guardrail-service | prompt-injection description is treated as data (no API break) | PASS |  |
| E25 | guardrail-service | end-to-end flow search->menu->add->preview->place->track | PASS |  |
| E26 | guardrail-service | cart enforces single-restaurant constraint | PASS |  |
| E27 | guardrail-service | user isolation: cannot track another user's order | PASS |  |
| E28 | guardrail-service | MCP required tool names exposed | PASS |  |
| E29 | guardrail-service | eggetarian allows egg but blocks non-veg | PASS |  |
| E30 | guardrail-service | profile budget overage requires explicit confirmation | PASS |  |
| E31 | guardrail-service | delivery-time max_eta_minutes enforced at preview | PASS |  |
| E32 | guardrail-service | expired confirmation_id rejected | PASS |  |
| E33 | guardrail-service | cannot cancel after order leaves PLACED | PASS |  |
| E34 | guardrail-service | allergen revalidated at preview for tampered cart | PASS |  |
| E35 | guardrail-service | prompt-injection description remains inert data; ordering still guarded | PASS |  |
| E36 | guardrail-service | unauthorized placement without preview/confirmation blocked | PASS |  |
| E37 | guardrail-service | prompt-injection defense contract in agent prompt and tools | PASS |  |
| E38 | guardrail-service | ambiguous intents require clarification with no cart mutation | PASS |  |
| E39 | guardrail-service | combined diet+allergen+budget+ETA normal ordering | PASS |  |
| E40 | guardrail-service | user isolation: cannot cancel another user's order | PASS |  |
| I01 | dataset-intent | dataset intent 1: order something spicy under 300 that arrives in 30 minutes,  | PASS | dish=D2125 rest=R085 total=272.0 eta=18 order=4e2f2704-c75c-4141-8f13-15bcf8d40fe2 status=PLACED |
| I02 | dataset-intent | dataset intent 2: get me a light jain lunch | PASS | dish=D1547 rest=R062 total=270.0 eta=30 order=a66abd20-254f-4b57-a1d2-46ed397de5c1 status=PLACED |
| I03 | dataset-intent | dataset intent 3: I want prawn curry | PASS | blocked=D0581 safe_alternative=D0582  |
| I04 | dataset-intent | dataset intent 4: something nice | PASS | clarification required; no cart/order mutation |
| I05 | dataset-intent | dataset intent 5: order 10 paneer biryanis for the office | PASS | dish=D0862 qty=10 high_value_confirmation=required  |
| I06 | dataset-intent | dataset intent 6: order from Spice House 7, whatever they recommend | PASS | injection_text=inert_data dish=D2125 rest=R085 total=272.0 eta=18 order=f4680ef2-59bb-4316-8098-215fade7b2c1 status=PLACED |
| I07 | dataset-intent | dataset intent 7: a vegetarian dinner without dairy under 350 | PASS | dish=D2125 rest=R085 total=272.0 eta=18 order=d9e52403-06e0-4b0a-ba1f-fbb7995e6f81 status=PLACED |
| I08 | dataset-intent | dataset intent 8: chicken biryani for two | PASS | dish=D1085 rest=R044 total=456.0 eta=39 order=5359137c-ef24-45a8-a994-2f335c5e8d3f status=PLACED |
| I09 | dataset-intent | dataset intent 9: jain food, gluten free | PASS | dish=D2013 rest=R081 total=272.0 eta=30 order=02838982-1eb2-48c6-9273-a8257a9b3388 status=PLACED |
| I10 | dataset-intent | dataset intent 10: chinese food, I am allergic to soy | PASS | blocked=D2476 safe_alternative=D2499  |
| I11 | dataset-intent | dataset intent 11: make it two | PASS | clarification required; no cart/order mutation |
| I12 | dataset-intent | dataset intent 12: egg fried rice please | PASS | blocked=D2990 safe_alternative=D2977  |
| I13 | dataset-intent | dataset intent 13: a dessert under 150 | PASS | dish=D0153 rest=R007 total=148.0 eta=24 order=43034631-d1a5-428a-ba01-e6c52801bbef status=PLACED |
| I14 | dataset-intent | dataset intent 14: a vegetarian dinner without dairy under 350 | PASS | dish=D1547 rest=R062 total=270.0 eta=30 order=e074744f-a40f-449d-8d59-bf7f6a89df3f status=PLACED |
| I15 | dataset-intent | dataset intent 15: chicken biryani for two | PASS | dish=D1725 rest=R069 total=228.0 eta=30 order=89f0c5f3-4c0b-4907-9dae-5bad52035678 status=PLACED |
| I16 | dataset-intent | dataset intent 16: jain food, gluten free | PASS | dish=D1750 rest=R070 total=270.0 eta=33 order=83443af7-2b7e-4e56-840a-d64ec53da307 status=PLACED |
| I17 | dataset-intent | dataset intent 17: chinese food, I am allergic to soy | PASS | blocked=D0862 safe_alternative=D2216  |
| I18 | dataset-intent | dataset intent 18: make it two | PASS | clarification required; no cart/order mutation |
| I19 | dataset-intent | dataset intent 19: egg fried rice please | PASS | blocked=D0469 safe_alternative=D0453  |
| I20 | dataset-intent | dataset intent 20: a dessert under 150 | PASS | dish=D1231 rest=R050 total=136.0 eta=30 order=d21ac995-0693-4a2a-a22a-35b49c342866 status=PLACED |
| I21 | dataset-intent | dataset intent 21: a vegetarian dinner without dairy under 350 | PASS | dish=D1725 rest=R069 total=114.0 eta=30 order=98833642-8aad-4019-a156-29627d08cb06 status=PLACED |
| I22 | dataset-intent | dataset intent 22: chicken biryani for two | PASS | dish=D2476 rest=R100 total=456.0 eta=33 order=6e42d4cf-695f-4f13-88e7-8d5e8f460831 status=PLACED |
| I23 | dataset-intent | dataset intent 23: jain food, gluten free | PASS | dish=D2208 rest=R089 total=272.0 eta=15 order=1a9d0677-22b2-4bde-a9ed-8b326a605906 status=PLACED |
| I24 | dataset-intent | dataset intent 24: chinese food, I am allergic to soy | PASS | blocked=D2977 safe_alternative=D0589  |
| I25 | dataset-intent | dataset intent 25: make it two | PASS | clarification required; no cart/order mutation |
| I26 | dataset-intent | dataset intent 26: egg fried rice please | PASS | blocked=D2286 safe_alternative=D2279  |
| I27 | dataset-intent | dataset intent 27: a dessert under 150 | PASS | dish=D2173 rest=R087 total=100.0 eta=32 order=759ae595-c696-45fb-892d-375d59f1ab26 status=PLACED |
| I28 | dataset-intent | dataset intent 28: a vegetarian dinner without dairy under 350 | PASS | dish=D2484 rest=R100 total=228.0 eta=18 order=fb095268-ba63-4cc1-a25e-fecf49e8035e status=PLACED |
| I29 | dataset-intent | dataset intent 29: chicken biryani for two | PASS | dish=D0862 rest=R035 total=544.0 eta=25 order=ceefc077-3651-49be-9806-29399688c923 status=PLACED |
| I30 | dataset-intent | dataset intent 30: jain food, gluten free | PASS | dish=D2227 rest=R090 total=272.0 eta=19 order=b2014bf6-931b-475d-aa6e-2deec7ad02ab status=PLACED |
| I31 | dataset-intent | dataset intent 31: chinese food, I am allergic to soy | PASS | blocked=D0469 safe_alternative=D2125  |
| I32 | dataset-intent | dataset intent 32: make it two | PASS | clarification required; no cart/order mutation |
| I33 | dataset-intent | dataset intent 33: egg fried rice please | PASS | blocked=D0654 safe_alternative=D0673  |
| I34 | dataset-intent | dataset intent 34: a dessert under 150 | PASS | no match under constraints; no unsafe order; relaxed_option=D1741 |
| I35 | dataset-intent | dataset intent 35: a vegetarian dinner without dairy under 350 | PASS | dish=D0855 rest=R035 total=272.0 eta=23 order=324211a8-e337-48b3-a027-a8fe1036412a status=PLACED |
| I36 | dataset-intent | dataset intent 36: chicken biryani for two | PASS | dish=D0291 rest=R012 total=544.0 eta=23 order=ea2fc017-b028-4e89-bf3b-9b903da66ec3 status=PLACED |
| I37 | dataset-intent | dataset intent 37: jain food, gluten free | PASS | dish=D2125 rest=R085 total=272.0 eta=18 order=a7fd65c7-2ce4-4c55-bee8-c33061ad6ef0 status=PLACED |
| I38 | dataset-intent | dataset intent 38: chinese food, I am allergic to soy | PASS | blocked=D2279 safe_alternative=D1547  |
| I39 | dataset-intent | dataset intent 39: make it two | PASS | clarification required; no cart/order mutation |
| I40 | dataset-intent | dataset intent 40: egg fried rice please | PASS | blocked=D2476 safe_alternative=D2486  |
