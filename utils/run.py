import fire

def run(main):
    try:
        fire.Fire(main)
    except fire.core.FireExit:
        print('Common error: not using flags to specify arguments (positional arguments disallowed)')
        print('Common error: not using quotations around input arguments')
        raise
