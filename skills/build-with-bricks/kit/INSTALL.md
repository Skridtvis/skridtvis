# What a new machine needs

The pages need nothing. The building tools need only the connection (`../connect.md`). The rest of this page is for the whole kit.

## With one command

    python3 kit/install.py

(from the folder of this skill). It puts everything into one folder, `~/.build-with-bricks` (another with `--to FOLDER`): a Python environment, the parts library, the lists of made colours and a cache. About 160 MB of download and 850 MB on the disk; about a minute, longer on a slow line. It changes nothing else: to take it all away, delete that folder. If you have the LDraw library already, `--ldraw /path/to/ldraw` saves most of it.

The texts start the commands of the kit with

    ~/.build-with-bricks/python

That starts Python with every setting in place, also in a new terminal. With another folder, or installed by hand, write your own `python` there.

It needs **Python 3.11 to 3.14** and **a C compiler** (macOS: `xcode-select --install`; Linux: `gcc`). Look first: `python3 --version`. The Python that comes with macOS is too old (3.9). 3.15 is too new: the SDK does not install there. If a good one is on the path beside it, the script finds it.

The script does not run on Windows: there do it by hand, as below. On Linux do the same if the script stops.

## By hand

Stand in a folder of your own, not in the skill: what you make here stays there.

1. **Python environment**, 230 MB. Name the version: plain `python3` may be another one.

       python3.14 -m venv venv && source venv/bin/activate
       pip install bricklayer-sdk==0.1.0 pillow==13.0.0

   Versions that work together: numpy 2.5.5 (2.4.6 on Python 3.11), python-fcl 0.7.0.11 (both come with the SDK) and pillow 13.0.0.
2. **The LDraw parts library**, for pictures, for the check K-SEE and for exact colour names: https://library.ldraw.org/library/updates/complete.zip, 137 MB, unpacked about 600 MB. Unpacked in your home folder it is found by itself, as `~/ldraw`. Anywhere else: `export LDRAW_DIR=/path/to/ldraw`.
3. **A place for the cache:** `export KIT_CACHE=/path/to/a/folder`. Without it the renderer writes its files into `kit/render/`.
4. **The lists of made colours**, for `kit/modes/cli.py` and `kit/modes/partcolours.py`: `python /path/to/build-with-bricks/kit/modes/produced.py build`, once. It downloads public lists from rebrickable.com, 20 MB, at most once a day, into `~/.cache/model-skills` (or `MODEL_SKILLS_CACHE`). Without them both say that nothing was checked. It needs the parts library, so do it after step 2.

`source` and `export` last only as long as the terminal: in a new one, and in every new command of an agent that starts a fresh shell, say them again.

Then `python /path/to/build-with-bricks/kit/tools/doctor.py --quick` says what is missing, all but the lists of colours. Without `--quick` it also runs the tests of the colour check, some seconds. The first picture takes a moment longer: the renderer is compiled then.

Needs none of this: `find`, `show` and `ldr` of `kit/solutions/sol.py` (any Python 3.9 or later), `kit/abstraction/acard.py`, and `find` and `show` of `kit/techniques/tech.py` (any Python 3.11 or later). `kit/hands/hands.py` needs plain Python and a connection: an address in `HANDS_URL`, or a `hands.sock` that whoever starts the builder sets up.
