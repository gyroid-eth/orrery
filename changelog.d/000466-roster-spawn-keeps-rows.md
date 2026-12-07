### New agent の起動中に左の roster から既存の行が消えないようにしました

- 未観測 (`running: null`) や `observation_truncated` の一覧では直前の行を残し、起動が終わった確かな一覧で置き換えます。
