### アプリの `backend.log` が、増え続けないように

ORRERY.app は、backend を起動する時に、5 MiB を超えた `backend.log` を `backend.log.1` に移して、新しい記録を始めます。残すのは1つ前までです。
