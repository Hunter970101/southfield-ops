"""Run one ops command by hand: python -m ops --db var/demo.db orders report

Goes through the same approval gate the agent does; an approve-tier command
asks on the terminal.
"""
import shlex
import sys

from . import db, policy, tools


def main(argv):
    path = 'var/demo.db'
    if argv[:1] == ['--db']:
        path, argv = argv[1], argv[2:]
    command = 'ops ' + ' '.join(shlex.quote(a) for a in argv)
    d = policy.classify(command)
    if d.tier == policy.BLOCK:
        print('BLOCKED: ' + d.reason)
        return 2
    if d.tier == policy.APPROVE:
        print('Needs approval:\n' + d.summary)
        if input('Allow once? [y/N] ').strip().lower() != 'y':
            print('Denied.')
            return 1
    con = db.connect(path)
    try:
        print(tools.run(con, command))
    except tools.OpsError as e:
        print('ERROR: %s' % e)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
