"""Report an already finished local deployment. Never launches a command or reads logs."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.service_watch import report_deployment


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project",help="Short non-sensitive project label")
    parser.add_argument("exit_code",type=int)
    args=parser.parse_args()
    try:
        accepted=report_deployment(args.project,args.exit_code)
    except ValueError as error:
        parser.error(str(error))
    if not accepted:
        parser.error("Enable deployment alerts in Aeris first.")
    print("Failure queued for notification." if args.exit_code else "Success recorded.")


if __name__=="__main__":
    main()
