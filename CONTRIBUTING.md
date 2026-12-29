# Bring something back

Ideas are welcome from everybody. You need a GitHub account, and what you send is public, with your GitHub name.

## An idea, a correction, a model you built

Open "Issues", "New issue", and take one of the five forms:

| Form | For |
|---|---|
| A way to build | a corner that closes, a round wall, a sideways panel |
| A small idea | one part used in a way worth keeping, or a few parts that make a small thing, as in our Solutions |
| A nickname | what builders call a part |
| A correction | something here does not hold, or is wrong |
| A build by hand | one of our models in real bricks: what held, and what broke |

**Say where it failed.** That is the most useful line. If you have a model file, paste its text into the form: a program looks at it and answers with places to look at. It turns nothing down; people decide.

**What we can take:** your own words and your own pictures. If somebody else showed you the idea, name them. Text or pictures copied from others we cannot take, nor data from a source that does not allow it.

**What happens then:** we read it, try it, and say yes, not yet or no, with the reason. What goes in is credited to you, or to "a reader" if you wish.

## A fault in a program

Open a blank issue. Say what you did, what you expected and what came, with the model file if there is one, and your system and Python version.

## A change to a program

Send a pull request. For anything large, open an issue first, so that you do not work for nothing.

- One subject for each pull request, with a test that fails without it.
- Run the tests that belong to what you changed:

      python3 release/test_pack.py        # the pages and the files for the apps; needs only Python
      ~/.build-with-bricks/python skills/build-with-bricks/kit/modes/test_modes.py

  The tests of the server: [`server/README.md`](server/README.md), "Tests".
- Plain words on the pages, and nothing claimed that was not tried.

## Licences

What you send goes out under the licences of this repository: programs under the Apache License 2.0, texts, data, models and pictures under CC BY 4.0. Send only what you may give away under them.
