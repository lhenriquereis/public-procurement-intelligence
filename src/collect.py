import argparse
from src.procurement import collect, save_snapshot


def main():
    parser = argparse.ArgumentParser(description='Download a bounded PNCP publication query')
    parser.add_argument('--start',default='2026-11-18')
    parser.add_argument('--end',default='2026-11-24')
    parser.add_argument('--state',default='RJ')
    parser.add_argument('--max-pages',type=int,default=40)
    args = parser.parse_args()
    def report(message):
        print(message, flush=True)

    report(f"Starting PNCP collection: {args.state.upper()} | {args.start} to {args.end}")
    report("HTTP timeouts: 10s connection / 60s read. Press Ctrl+C to cancel.")
    try:
        rows, meta = collect(args.start,args.end,args.state.upper(),args.max_pages,progress=report)
        report("All pages received and validated. Saving SQLite snapshot...")
        save_snapshot(rows,meta)
    except KeyboardInterrupt:
        report("Collection interrupted. No partial query is saved.")
        raise SystemExit(130)
    print(f"Collected {len(rows)} unique records across {meta['pages']} pages.")
    print(f"Saved SQLite snapshot: {meta['state']} | {meta['start']} to {meta['end']}")


if __name__ == '__main__':
    main()
