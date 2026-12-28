"""Jalankan Freqtrade, lalu pastikan prosesnya benar-benar selesai.

Freqtrade 2026.11 bisa menggantung setelah gagal start (misalnya Bybit tidak terjangkau), sehingga
pengawas seperti systemd tidak tahu bot sudah mati. Di sini proses ditutup dengan kode keluarnya.
"""

from __future__ import annotations

import logging
import os
import sys


def main() -> None:
    from freqtrade.main import main as freqtrade_main

    code = 1
    try:
        freqtrade_main(sys.argv[1:])
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else int(e.code is not None)
    except KeyboardInterrupt:
        code = 130
    finally:
        logging.shutdown()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)


if __name__ == "__main__":
    main()
