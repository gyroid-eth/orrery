### auto mode の承認画面を記録の command と照合する

Bash の承認画面で、最後の区切り線の下に出る auto mode の注記（`Rule … overrides auto mode.` と `/permissions to let auto mode decide` の 2 行）を command に含めないようにしました。画面の最初の区切り線より上に description 行が出た場合は、その行を記録の `description` と照合し、区切り線より下の行を記録の command と照合します。両方が一致したときだけ cockpit とスマホに Yes / No を出します。画面に description 行があるのに記録の `description` と一致しない場合、または記録に `description` が無い場合は、従来どおり端末での確認に残します。画面に description 行が無い場合は、従来どおり `visible` 全体を command と照合します。
