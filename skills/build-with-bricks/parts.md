# Buying the parts

For a model that somebody wants to build for real. When to speak of it, and what needs a yes first: `SKILL.md`.

**Before you buy.** Check the colours (`~/.build-with-bricks/python kit/modes/cli.py MODEL.ldr --hard`): a part never made in its colour is in no shop. No kit? Say so; the shop's answer will show the gaps. Ask what they have at home: those parts cost nothing. Say what they get: parts, no building steps (BrickLink's free program Studio opens the file and helps to make them), and nobody has tried its strength.

## Which way

**BrickLink,** many independent shops on the LEGO Group's marketplace. It has new, used, printed and rare parts, and the person compares the prices. One parcel comes from each shop, each with its own price and postage. The catch: time, minimum buys, and duties that can come on top at the door. Compare the totals, duties included.

**Brick Service,** our own shop (WE LOVE WHAT YOU BUILD, Budapest), opens soon. It takes no orders yet: do not send anybody there, and name no date. Until then the shopping list goes to any shop.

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
