# Notices

What this package is made of, and under which terms each thing in it stands. The people are in `CREDITS.md`.

## The licence of this package

- **The programs**: every `.py`, `.c`, `.js` and `.sh` file, the `Dockerfile`, the settings files beside them (`requirements*.txt`, `.dockerignore`, `.gitignore`, and in `server/door/` the `.toml` and `.json` files) and everything in `.github/`: Apache License 2.0, the file `LICENSE`.
- **The texts, the data, the models and the pictures**: every other file of ours, such as `.md`, `.json`, `.csv`, `.ldr`, `.mpd`, `.dat`, `.xml` and `.png`: Creative Commons Attribution 4.0 International (CC BY 4.0), the file `LICENSE-DATA`.
- **60 of the building techniques**: Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/), because they rest on sources under that licence. It holds for the card, the layout, the picture and the line in the lists of each of them. `kit/techniques/SOURCES.md` marks them and names the sources, and each of these cards says it at its end. Whoever hands on such a card, changed or not, gives credit and keeps that licence.
- **The Solutions** (`kit/solutions/`): the words on the cards and the programs are ours, as above. The parts of each card and their places (`data/ldr.json` and the parts lists) are cut out of a model and stay under the licence of that model: 581 CC BY 2.0 (https://creativecommons.org/licenses/by/2.0/), 400 CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), 1 MIT, 2 public domain. 219 of those under CC BY 4.0 are cut from our own models and drawings; the cards say 'Our own model' or 'Our own drawing', and you credit us as said above. 21 of these are drawn after an official set: the licence is for our drawing, the design of the set is the LEGO Group's. `kit/solutions/SOURCES.md` names for each card the title, author, licence, link and what was changed, and holds the text of the MIT License. Whoever hands on a card or its parts passes these on: every card and every text ends with them.
- **Not ours to license:** the Rebrickable figures, the LDraw places, names and colours, and all else named below as the work of others. There the terms named below count. The two licences give no right to anybody's trademark.

Copyright 2026 David Kokai. To credit us, name Skridtvis, David Kokai, link https://github.com/Skridtvis/skridtvis, name the licence with its address, and say whether you changed anything.

## Software and data the kit uses

- **BrickWright** (`bricklayer-sdk` on PyPI; https://github.com/AvaLovelace1/brickwright), licensed MIT AND CC-BY-2.0 AND CC-BY-4.0. The kit imports it; it is not copied here. It brings data made from the LDraw.org Parts Library, from BrickNet (https://github.com/kulits/BrickNet, MIT, Copyright (c) 2026 Peter Kulits) and from Rebrickable.
- **The LDraw Parts Library** (https://library.ldraw.org/). Parts are licensed CC BY 4.0, older parts CC BY 2.0 and CC BY 4.0, as each file's `!LICENSE` line and the library's `CAreadme.txt` say. You download your own copy; no part file is included. From it come the part numbers and part titles, measured sizes, offsets and angles, and the colour codes and names in `kit/modes/colours-free.json`, which follow `LDConfig.ldr` (update of 2026-11-09), with the LEGO colour numbers it lists. A bent hose that the kit writes into a model holds short lengths of the part's own LDraw shape: such a model carries LDraw geometry under the terms above. LDraw is a trademark owned and licensed by the Estate of James Jessiman.
- **Places of parts** (`kit/known_joints/library_joints.json`): from ready-made assemblies of the LDraw Parts Library, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), their authors in `CREDITS.md`. Changed: only the place of one part relative to another was taken.
- **Measures from models of official sets**: the other places in `kit/known_joints/`, the places in `kit/own_places.py` and the sizes in `kit/abstraction/extents.csv` (medians per class) were measured from files of the LDraw Official Model Repository (https://library.ldraw.org/omr). Each file names its own author and licence. No whole model file is included; 661 of the Solutions (below) are a few parts each, cut from such files.
- **Rebrickable** (https://rebrickable.com). `kit/abstraction/rebrickable-part-counts.json` holds the part counts of the sets that the abstraction catalogue names, from Rebrickable's downloads. The size classes and the part counts in the texts of that catalogue rest on them too. Rebrickable's terms on its download page (https://rebrickable.com/downloads/, read 2026-12-23): "Free for personal and commercial use, provided you acknowledge Rebrickable as your data source." These figures are not under our licence. `kit/modes/produced.py` downloads Rebrickable's public files on your machine, at most once a day; none of them is included. The rows in `kit/modes/fixtures/` are invented for the tests.
- **BrickLink** (https://www.bricklink.com): no data of it is included. If you have its program Studio installed, the translator reads part and colour numbers from Studio's own tables on your machine.
- **Pillow**, **numpy** and **python-fcl** are imported, not copied.
- **The server** (`server/` in the repository; it is not in the files an app takes) has a list of its own: `server/NOTICE` and `server/PACKAGES.md`.

## Knowledge in our own words

- **The technique catalogue** (`kit/techniques/`): 307 building techniques in our own words. Seven are our own work; the others are drawn from articles, forum threads, videos and model files that their authors put online. `kit/techniques/SOURCES.md` names for each of them who showed it, where, and the licence if the page states one. Those ideas are theirs; the words and the layouts are ours. 60 of them rest on sources under a share-alike licence and stand under it too (above). Two layouts equal small models of brick.camp, CC BY 4.0; they are named there.
- **The abstraction catalogue** (`kit/abstraction/`): statements in our own words about what official LEGO sets keep, drop and enlarge, made by eye from one official picture per set. It names set numbers and a short description. No picture is included.
- **The Solutions** (`kit/solutions/`): 984 small things, each a few parts cut out of a model: 661 from the LDraw Official Model Repository (https://library.ldraw.org/omr/sets), 100 from brick.camp (https://brick.camp/), 4 from models that builders gave free, 21 from our own drawing of an official set, 198 from our own models. Changed in every one: the parts were cut out of the whole model. Changed in some: colours or part numbers, or parts moved a little so that their joints line up, as each card says. The words are ours. Colours and part numbers were compared with sales data and with parts lists of sets; no such data is included.
- **The pages in `library/`** are our own; the vehicle guide also draws on what builders have published.

## Pictures

No photograph is included. The pictures in `pictures/`, `kit/techniques/data/pictures.json` and `library/knowledge/gallery/` are our own renders of our own models, drawn from LDraw part shapes with plain studs.

When you build from a photograph, you need the right to use it. A model of a protected work (a recent building, a sculpture, a character) may itself need permission; that is yours to check.

## Trademarks

LEGO is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this package. BrickLink, Studio, Rebrickable and other names belong to their owners. Part numbers are those of the LDraw library unless another system is named.

## What is not here

No model, no instructions and no parts list of any commercial product. The finished models here are our own: the examples in the kit, a crab and a rooster that test the server, and the fox of the front page. No part geometry; the `.dat` files in `kit/modes/fixtures/` are invented for the tests. No photographs. No Rebrickable or BrickLink database. No supplier connection in the kit: `parts.md` names the address of our own shop, and nothing calls it by itself.
