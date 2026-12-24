"""Building modes for the kit: free, produced (the default) and sourceable.

    import sys; sys.path.insert(0, "path/to/kit/modes")
    import check, common
    lines = common.read_model("model.ldr")
    result = check.run(lines, "produced")
    print(check.report(result))

The command: ~/.build-with-bricks/python kit/modes/cli.py --help
"""
