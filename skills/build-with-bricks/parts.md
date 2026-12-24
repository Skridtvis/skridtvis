# Buying the parts

For a model that somebody wants to build for real. When to speak of it, and what needs a yes first: `SKILL.md`.

**Before either way.** Check the colours (`~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --hard`): a part never made in its colour is in no shop. No kit? Say so; the shop's answer will show the gaps. Ask what they have at home: those parts cost nothing. Say what they get: parts, no building steps (BrickLink's free program Studio opens the file and helps to make them), and nobody has tried its strength.

## Which way

| | BrickLink | Brick Service, ours |
|---|---|---|
| **What** | many independent shops on the LEGO Group's marketplace | one shop: WE LOVE WHAT YOU BUILD, Budapest |
| **Best for** | used, printed and rare parts; a few small ones; comparing prices yourself | a whole model with little effort |
| **What comes** | one parcel from each shop | one parcel, sent within four weeks of payment |
| **The price** | each shop has its own, with its own postage | one total before you pay, shipping included: with VAT in the EU, with duties and taxes outside it |
| **The catch** | your time; minimum buys; duties can come on top at the door | new, unprinted parts only; not every country; a small-order fee, EUR 10 up to EUR 10 of parts, shrinking to none at EUR 30 |

BrickLink suits people who like to compare, need a few parts, or are happy with used ones; ours, people who want one box and no homework. Which is cheaper? Used parts and patience speak for BrickLink, many postages against it. Compare the totals, duties included.

## BrickLink

The person does the clicking, because BrickLink asks robots to stay off its pages. You prepare the list and explain.

1. **Account:** a LEGO account.
2. **Wanted list:** the page "Upload to Wanted List" takes your `.ldr`, up to 200 KB. Is it larger? Studio has a button "Add to Wanted List". Or write the list as XML, without an `<?xml` line:

       <INVENTORY>
       <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3001</ITEMID><COLOR>5</COLOR><MINQTY>12</MINQTY><CONDITION>N</CONDITION></ITEM>
       </INVENTORY>

   The numbers are BrickLink's own. Colours differ (red is 4 in LDraw, 5 there), part numbers sometimes (3070b is 3070): `~/.build-with-bricks/python kit/modes/translate.py colour 4`, `translate.py part 3070b`, both read from Studio on this machine. Without Studio look the colour up in BrickLink's colour guide and the part in its catalogue, or upload the `.ldr`, which needs no numbers. `N` is new, `U` used. Compare the list with your model before saving it.
3. **Shops:** "Easy Buy" fills carts in several shops by price and usual postage. For fewer parcels, pick on the "Buy" page: the shops with most of your list stand first.
4. **Each cart:** look for a minimum buy, parts sold only in tens, new or used, postage and handling.
5. **Order,** shop by shop; each order is binding. Shops with a lightning bolt show the postage at once. Others send an invoice first: pay after it.

## Brick Service

1. **Ask, with a yes.** Say this first: every model file sent there is kept, also when only a price is asked. It is kept exactly as sent, with any name that stands in it, in private storage, without a time limit, until its owner asks to delete it. It is used inside the company only; nothing from it is published or sold without asking. How to have it deleted: https://welovewhatyoubuild.com/bricks/shop/legal/privacy, section 8. If you send it yourself, only that exact file, unchanged, gets it deleted later: keep it for the person, and say so before you send. Then the person uploads it at https://welovewhatyoubuild.com/bricks/shop, or you ask through its tools (MCP, no key) at https://mcp.welovewhatyoubuild.com/mcp: `quote_model` takes the text of the `.ldr`, `quote_list` a list in BrickLink's numbers. With `quote_list` no model file is sent, and without a key the list is not kept. Both need the country; `list_destinations` names those we send to.
2. **Read the answer out:** the total, the delivery time, what cannot be supplied and why, and each part that comes under another number or as an equivalent: its shape can differ. Say that the price is worked out again when the checkout opens. Offer to swap a missing part.
3. **Order only after a clear yes,** with `place_order` and only the details they gave you for it: these fill in the checkout page. The price is worked out again at that moment; if it is no longer the one they said yes to, say so first. On the page the person checks the order (parts left out and a VAT number are not shown there), reads and accepts the Brick Service Terms, and pays, within 24 hours. An order nobody pays runs out. You never pay.
