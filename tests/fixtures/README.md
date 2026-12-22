# 試験の基準入力（V3・CT-279）

移動前の `9fc999b` の `evidence/` 以下から、同じ相対名で移した入力を示す。SHA-256 は移動時の値。書き込み先は[検証記録の書式](../../evidence/README.md)を参照。対象は合成資料、比較基準、固定された試験コードとその依存物。実資料12件は保留。

[固定スクリプトの一時配置](../../tools/rebuild/fixture_layout.py)は実行中だけ元の深さと名前を再現する。スクリプトに残る旧パスやハッシュ表のキーは当時の記録で、リポジトリの検証記録を入力として使わない。ローカルの信頼できるチェックアウトで `python tools/verify.py spec work rebuild` を実行する。旧版を再現する heritage/gates.py は当時のソースも要求するため現行候補の判定には使わない。

## a1

読取元　tests/rebuild/a5.py

| 入力 | SHA-256 |
|---|---|
| [a1/summary.json](a1/summary.json) | `c12a787416281d47d6421252f11c60df8eff8bbbd116d6af3f73dbd509766db1` |

## advance

読取元　tools/rebuild/check_candidate.py、tests/rebuild/{advance_excel,advance_fidelity,advance_score,advance_slides,wordflow}.py

| 入力 | SHA-256 |
|---|---|
| [advance/before-controls/observations.json](advance/before-controls/observations.json) | `41a31a42a152fc693aa5e106def8a4f0810b374b1d2ddba9b237ba92729a6e6d` |
| [advance/before/examples-meeting.pptx-1.png](advance/before/examples-meeting.pptx-1.png) | `ba53088ffc86ec9ced95d142f686e02d01e9a6acdee503d10734a0c39e4b6f76` |
| [advance/before/examples-plan.docx-1.png](advance/before/examples-plan.docx-1.png) | `695ec2bcc993f4e6f00275c60b16a7ae8074a93995e27e5613575b6b55735f4f` |
| [advance/before/examples-plan.docx-2.png](advance/before/examples-plan.docx-2.png) | `53df7927e1d8c36606b6bdd3246e1dc122091c9c541cd84bdc22eaffbc1e5efd` |
| [advance/before/examples-tracker.xlsx-1.png](advance/before/examples-tracker.xlsx-1.png) | `563bcbb71062cae120fe2f6021f4c70b3eef0076dfab2d7e4dfaf15fc29bf71e` |
| [advance/before/missing.xlsx-1.png](advance/before/missing.xlsx-1.png) | `204cc7a6b41f3ef9703e5a087073b25f592b2abaff66ec36aad3f16d3f5f167e` |
| [advance/before/observations.json](advance/before/observations.json) | `6525089ae140761b6a39602f332159fc50e4b3035c57fafc6c6554b94daf558d` |
| [advance/control.sha256](advance/control.sha256) | `6fb53016d7a5ad9d9e50102283ab13d68f6be8995a012887e8f72bb73270835a` |
| [advance/controls/current/examples-meeting.pptx-1.png](advance/controls/current/examples-meeting.pptx-1.png) | `caeb282c622f2c5f1e0e82bbcf7c48f8285f4f9d82fee5d8ee5e7d5422e8a12c` |
| [advance/controls/current/examples-plan.docx-1.png](advance/controls/current/examples-plan.docx-1.png) | `695ec2bcc993f4e6f00275c60b16a7ae8074a93995e27e5613575b6b55735f4f` |
| [advance/controls/current/examples-plan.docx-2.png](advance/controls/current/examples-plan.docx-2.png) | `53df7927e1d8c36606b6bdd3246e1dc122091c9c541cd84bdc22eaffbc1e5efd` |
| [advance/controls/current/examples-tracker.xlsx-1.png](advance/controls/current/examples-tracker.xlsx-1.png) | `311c68eaee2ab8de8af4e47df9b9aad046e40e155d60287f460ba2c3fbda33cc` |
| [advance/controls/current/observations.json](advance/controls/current/observations.json) | `3e311d178a542d3e95ca8cad83e2f3cbdd71b02ac1ef9e478349a2210cf4816b` |
| [advance/controls/excel.json](advance/controls/excel.json) | `a1c24c17e1289201a3595e929b15205c3300f1dc387db3275b46af39c77ad390` |
| [advance/controls/fidelity.json](advance/controls/fidelity.json) | `11e74d1a463fed7308f38cfae8525088dabe5cd53444803bc7f0422b348b7342` |
| [advance/controls/slides.json](advance/controls/slides.json) | `3200788589601d901dd882f53652a6f9de9a82902722f2005a87cde89bfc7282` |
| [advance/excel-before.json](advance/excel-before.json) | `b3c97eff803eb63d59631643bc93a522d56b7fa4a9a3e3e2f2553b32e7ecbd2a` |
| [advance/initial/screen.json](advance/initial/screen.json) | `aaa748c182336bf9b12d6b323e9164e19ff3c072df81639673e92cd6f5843d3d` |
| [advance/initial/screen/examples-meeting.pptx-1.png](advance/initial/screen/examples-meeting.pptx-1.png) | `caeb282c622f2c5f1e0e82bbcf7c48f8285f4f9d82fee5d8ee5e7d5422e8a12c` |
| [advance/initial/screen/examples-plan.docx-1.png](advance/initial/screen/examples-plan.docx-1.png) | `695ec2bcc993f4e6f00275c60b16a7ae8074a93995e27e5613575b6b55735f4f` |
| [advance/initial/screen/examples-plan.docx-2.png](advance/initial/screen/examples-plan.docx-2.png) | `53df7927e1d8c36606b6bdd3246e1dc122091c9c541cd84bdc22eaffbc1e5efd` |
| [advance/initial/screen/examples-tracker.xlsx-1.png](advance/initial/screen/examples-tracker.xlsx-1.png) | `311c68eaee2ab8de8af4e47df9b9aad046e40e155d60287f460ba2c3fbda33cc` |
| [advance/old-native.json](advance/old-native.json) | `6d9390a8e9fdaec965e2cf2b78964ededbf797a6b93e420d6ffeb58333957a63` |
| [advance/pre.sha256](advance/pre.sha256) | `3612a950f523fa54992a1ffb2dae437ea780b915d35a01342bd67ce2fa2799d0` |
| [advance/protocol.md](advance/protocol.md) | `8e1db56cf0c9666fb4d684981f9c5a68fbb36cb8f6074255bd9698bd6fc4e203` |
| [advance/reference.json](advance/reference.json) | `d108295f752ae469e9eee6519a1657f8f6a25209303dbe8327379dc6d58e4615` |
| [advance/reference.py](advance/reference.py) | `b19ab3df6889aa048377d34cd8fcf8209a8a35965a5496aa09ff57f16d92992f` |
| [advance/slide-before.json](advance/slide-before.json) | `fda07c75057e0283a3afa16fad624daca9facfe88db9234feef21f70ac521386` |

## advance-office

読取元　tools/rebuild/{check_candidate,load_summary}.py、tests/rebuild/wordflow.py

| 入力 | SHA-256 |
|---|---|
| [advance-office/files/Miruplex-Advance.docx](advance-office/files/Miruplex-Advance.docx) | `c940f5b551bd5267b8487a0664aa86f5a63865486886915d7195f2eb1014792a` |
| [advance-office/files/Miruplex-Advance.pptx](advance-office/files/Miruplex-Advance.pptx) | `6d08805b6d6a2cea230a74ae1fbdccce4e897b60e9ef7f6fdae44d4fc14333da` |
| [advance-office/files/Miruplex-Advance.xlsx](advance-office/files/Miruplex-Advance.xlsx) | `bc96d0bec11982469eefaa2ca1899edbe02df8c0868e20b159c3a2a4b8cf085e` |
| [advance-office/result.json](advance-office/result.json) | `2656e78bd93d7c75136e7a4251da5ba3573c075d12b30c0da73a1db46d3c236d` |
| [advance-office/source.json](advance-office/source.json) | `2333d5f41eed10dcc50f88ae8871ca9ba1707ebf5ab1e4f35d9ef660f8254494` |

## business-samples

読取元　tests/ooxml/office.py、tools/harness/semantics.py

| 入力 | SHA-256 |
|---|---|
| [business-samples/hashes.json](business-samples/hashes.json) | `eb88160a5bdc8b655e7961bc771631ccde55431fad5cde1835946f770c114dfb` |
| [business-samples/live/results.json](business-samples/live/results.json) | `f3c14d5324030cb79ce177cc9e52dcd9b69972508678d0273407a0c7f569fe40` |

## compat

読取元　tools/rebuild/load_summary.py

| 入力 | SHA-256 |
|---|---|
| [compat/gradients.pptx](compat/gradients.pptx) | `a3ae9e37ccd771862eb68796ce2c7343dad6cf68d3f3a6fd765216d8471bdc96` |

## entry

読取元　tools/rebuild/check_candidate.py、tests/rebuild/{format-pins.json,extra_colors.py,extra_slides.py,format_screen.py,formats.py,test_candidate.py}

| 入力 | SHA-256 |
|---|---|
| [entry/d.json](entry/d.json) | `eafd93388daaf9f82807a24ba756b43748d6b23c9f294455f490cc9e96da0092` |
| [entry/d.md](entry/d.md) | `6fe1877cc4e424adf52221248dbc4d4d538e128d3c2b45bbdc49d9e74b26a65c` |
| [entry/d.py](entry/d.py) | `64fa3081acdcd7464bbf3846f8071a14d99b887565dab3a05b060d2e2ab766e0` |
| [entry/geometry.json](entry/geometry.json) | `4bfb342ae46c165fcc1f7dd5e2bcb8664dc0bbade5ed8cf15a39f0eb5aef4ccb` |
| [entry/geometry.md](entry/geometry.md) | `86ebe26726201505b4b45b9bac1f0614d810019dd6a1e4e22a1c60286dc52fe1` |
| [entry/geometry.py](entry/geometry.py) | `7fc1b8846394f3bf76b865de1de40b19e0266e278733ef2c523272a799aa8b0d` |
| [entry/p.json](entry/p.json) | `4d8cefb93a9650439666df17c6d5e34bb36f00e4e5da3262cfb1baa567eb95ff` |
| [entry/p.md](entry/p.md) | `d0807953bba5c40cfa605b3efb706832e08beefd355193c4b83a9a63e6b95792` |
| [entry/p.py](entry/p.py) | `b2f11d76543bb218fb7990ef571131135f924e24d5724779ab41939072fc7665` |
| [entry/pins.sha256](entry/pins.sha256) | `b7aaf76e0e9d8f4ca3cbf4269d9ee88ff4102f727c6438a8ecda7d63d28ba8ad` |
| [entry/x.json](entry/x.json) | `854cb80897c375248804ef7e3238a59d55b67b14c07826695986e2d86c7c6fc3` |
| [entry/x.md](entry/x.md) | `b3b4b9093e823730cae6df02ad2171f8fbec4881cfd7e34ad3f74d7536536cd9` |
| [entry/x.py](entry/x.py) | `f5bd23ca6e68716b10a19586c6e5d02e96db92659488196782f07bf2d2592470` |

## file-limit

読取元　demo/private/next/build.py

| 入力 | SHA-256 |
|---|---|
| [file-limit/candidate.json](file-limit/candidate.json) | `3ddd51389d4343bdb05c463a91fbddc6b3c3697cdbb0b7ac2ef464125c0bfe91` |
| [file-limit/formats.json](file-limit/formats.json) | `688c3ac921417a3e35ec171f9ac22039e92a079b49b99700d40e0f9f33477b83` |
| [file-limit/rebuild.json](file-limit/rebuild.json) | `4dd23ab9bc9a8e3438fa4ac9538af9a85a803dd4f239adfffb057d6f5f043f6c` |
| [file-limit/result.json](file-limit/result.json) | `0113a5af1fbc8dd6f8547ab5652fd0c1f12c56e48ccb86ad36f0a9626646892f` |
| [file-limit/wordflow.json](file-limit/wordflow.json) | `a11da393241704584cc8443c3443fac0a3232e5b405d0a5546af6118c196fa02` |

## heritage

読取元　tools/rebuild/{check_candidate,release_baseline}.py、tests/rebuild/candidate_browser.py、tests/rebuild/inputs.json

| 入力 | SHA-256 |
|---|---|
| [heritage/display-gate.json](heritage/display-gate.json) | `a4060a67723a296a7ecf45fc66c4caaecf184a9ff61809c6458e40633dc9871a` |
| [heritage/display.json](heritage/display.json) | `461b8d6862b74f9dfda9aee0667e98dfef8fafa21a07c6817812bab671d1ed0a` |
| [heritage/display.py](heritage/display.py) | `09928c4d153faf4f53b08124def618107e44a8b0b896504e95bc35edd539c74c` |
| [heritage/environment.md](heritage/environment.md) | `8f75123e8e7154bc0ba05c6afe13d22c73119882541f5ea27f9e24d39769b53b` |
| [heritage/foundation-gate.json](heritage/foundation-gate.json) | `35ae8f5d1e08915e13538bc9fc000262d7e44e5ec11c3eba2bec596c353120e1` |
| [heritage/foundation.py](heritage/foundation.py) | `a3f3c0d59d84d3cbae272ff2445d1aa8f1141d1a11ae3de49cf3fa15492c7fba` |
| [heritage/gates.py](heritage/gates.py) | `244cfe3316ab34aeed832c9d0d61b503afcade75454dc3aedde36420c772f73e` |
| [heritage/outputs.py](heritage/outputs.py) | `96a01e79d0cd5ff6e816f32010639bfc4cc14215ad1b4ff9b1ec6e2dc3020f74` |
| [heritage/previous.py](heritage/previous.py) | `ce07fac6d8ccdc5030375be6f478aaa429608d8e7348badefada75497bcd2e91` |
| [heritage/resolution-gate.json](heritage/resolution-gate.json) | `b87137d9b1d0be4593e41dc0efe772914f95beca9f31597215d38b98a39609a7` |
| [heritage/rules-gate.json](heritage/rules-gate.json) | `32672572096bffccc23c2338540d218f04550272ef28f88ff1597092519e48b7` |
| [heritage/rules-review.md](heritage/rules-review.md) | `11f3b11530a5f0eb910fc5cd600dadaac0ac03538e4aafa0b8aaa86b4aa3d6d4` |
| [heritage/screens/mapping.png](heritage/screens/mapping.png) | `054c30c12cadbb9e3cb952ab042e605ee710729afcb625f3677bcac62895a0ea` |
| [heritage/semantics.py](heritage/semantics.py) | `8b33f45ee202d005e8225f259f85d79e6928d3d93b5e5fff2438b1c54b964463` |
| [heritage/verify.sh](heritage/verify.sh) | `425e182db213be42dddbab0de0147c50f4c53585b59ab77574f22c69e27fe62e` |

## iso-refresh

読取元　tools/harness/semantics.py、tests/ooxml/refresh.py、tools/rebuild/{check_candidate,load_summary,release_baseline}.py、tests/rebuild/{inputs.json,test_load_summary.py}、demo/private/next/build.py、rc0/truth.py、release-plan/baseline.py、advance/reference.py

| 入力 | SHA-256 |
|---|---|
| [iso-refresh/W6-intake.xlsx](iso-refresh/W6-intake.xlsx) | `40cc3a87dccce8c681e8c4071d1d70e453a6ec8f6c3ea1d114e9e9a0f7109775` |
| [iso-refresh/examples/meeting.pptx](iso-refresh/examples/meeting.pptx) | `cdb9188e2920673e41d877c95d3223610e0964b6677cbe2d8cb880b9e53045f6` |
| [iso-refresh/examples/plan.docx](iso-refresh/examples/plan.docx) | `b271bd8f62ff7f3e9506c9208bd0b9e6aaacbdf9c9b720e6e1734a5706793fbc` |
| [iso-refresh/examples/tracker.xlsx](iso-refresh/examples/tracker.xlsx) | `9460c0c5ea1dfc6f3896137d41a8ec42707d8f1802c24ca56e5c762dcbbd2b24` |
| [iso-refresh/excel.tsv](iso-refresh/excel.tsv) | `f154043185a9e3eea5a59542029626d2f7f822eef60b0ae6f318d80c9c620a56` |
| [iso-refresh/pptx.tsv](iso-refresh/pptx.tsv) | `710aae520ebeef79e5c91412ab871c635fb7d88f35daeaf4bf111c7738833ea3` |
| [iso-refresh/red/result.json](iso-refresh/red/result.json) | `a5b20136575558bbcf1a36ff39dc22ca17ba4bf7f4d56240f082c0bad5b28c5a` |
| [iso-refresh/word.tsv](iso-refresh/word.tsv) | `5fd2064ebf1c95193c649602cb82ef49e7107640945638aa1b8d4326557f67be` |

## load-plan

読取元　tools/verify.py、tests/rebuild/test_fixture_layout.py、rc0/controls.py、tests/rebuild/inputs.json

| 入力 | SHA-256 |
|---|---|
| [load-plan/check.py](load-plan/check.py) | `04fa85782616d8ea638fe5c2e73e0376e317727fd89523b0497351a41504d5dd` |
| [load-plan/links.py](load-plan/links.py) | `92514da38bf107037e515a146692eb4b98256db12a3ff0c9ddc8df76801b04f8` |
| [load-plan/original-backlog.json](load-plan/original-backlog.json) | `a024fe99896b10a0c2802dbb1b0bcf1d0a77320ff05547d432a919c366aa1222` |
| [load-plan/test_links.py](load-plan/test_links.py) | `005fc4599230ccfb39f2c738f0a93a0b6a25d4c6e24c51beb698d957ea8a9d80` |

## office-fix

読取元　tools/harness/semantics.py、tests/ooxml/office.py、tools/rebuild/check_candidate.py、tests/rebuild/{inputs.json,a4.py,test_load_summary.py}、rc0/truth.py、release-plan/baseline.py

| 入力 | SHA-256 |
|---|---|
| [office-fix/fixtures.zip](office-fix/fixtures.zip) | `9d4efe1e2b9eb7562a390c3dc9dabc6200f3baf3b174c73135ff508cf8265b0d` |

## paginate

読取元　demo/private/next/{build,check}.py、tools/rebuild/load_summary.py

| 入力 | SHA-256 |
|---|---|
| [paginate/Miruplex-Pagination.docx](paginate/Miruplex-Pagination.docx) | `28f1bcadf2dbc7bbf015686934740dcd67874c0816f5ab1d634c3ef8f7ca3401` |
| [paginate/record.json](paginate/record.json) | `980724bf5179a31f23a91a0c88753cd62addf36ca93f050f04df903ddfa8571e` |
| [paginate/report/Miruplex-Pagination-Report.docx](paginate/report/Miruplex-Pagination-Report.docx) | `aaaae045df7b206950fa636acd9b765106760654748221e0700bfb9b32b506f4` |
| [paginate/result.json](paginate/result.json) | `dfaf991789461d5055af00a5af098b112631fa3394a95f08613cfe75519e999f` |

## phase2-3.txt

読取元　tests/compare_protocol.py

| 入力 | SHA-256 |
|---|---|
| [phase2-3.txt](phase2-3.txt) | `154f319969c7276f823a7c62e6c83d931c6e7bb39bf393ddade9d9f9b3046669` |

## phase41

読取元　tools/check_phase41.py

| 入力 | SHA-256 |
|---|---|
| [phase41/samples.json](phase41/samples.json) | `785cb6eda8d10a79cc4a8d610b5eaffbf1a787f040da27d42e3bfae95718a95a` |

## ppt-compat

読取元　src/ooxml/scene.rs、tools/harness/semantics.py、tests/ooxml/semantic_fix.py、tools/rebuild/check_candidate.py、tests/rebuild/{inputs.json,test_load_summary.py}、rc0/truth.py、release-plan/baseline.py

| 入力 | SHA-256 |
|---|---|
| [ppt-compat/title.pptx](ppt-compat/title.pptx) | `f79ce78d8af0596d467d0778c0069575b29b80787632d3cf833be236e72c5ef6` |

## rc0

読取元　tools/rebuild/{check_candidate,release_baseline,load_summary}.py、tests/rebuild/{load,limits,rich_screen,advance_fidelity,advance_score,test_candidate}.py、tests/regressions/test_rich_word.py、advance/reference.py

| 入力 | SHA-256 |
|---|---|
| [rc0/controls.json](rc0/controls.json) | `e79ad7bb4003bfdfb3f20d55071290d9431ab45351f760b3e5ee9ca5c0321710` |
| [rc0/controls.py](rc0/controls.py) | `9bbed08504c652e139e66574696a5af6cff9c88f6667e27af4d04e803d746a82` |
| [rc0/early.json](rc0/early.json) | `17ec5028fc242b3126ceaa7e09aacda58b7e1fba387587fd5a2af7e23a390ce2` |
| [rc0/proof.log](rc0/proof.log) | `60057935270403d103a2aaf72b346a6129e6267cab7cf5111b00d5a19d3092fd` |
| [rc0/truth.json](rc0/truth.json) | `036a2cb7e1533b6a77d7ee67cdd401fb4459413672d2bb2e0caa0a1231888863` |
| [rc0/truth.py](rc0/truth.py) | `8ab49971ce91cd64ab62c650a78e3dd507daa86d5aa614562d02e714cf6f6905` |

## rebuild-next

読取元　tools/rebuild/check_candidate.py、tests/rebuild/candidate_browser.py、tests/rebuild/inputs.json、heritage/verify.sh

| 入力 | SHA-256 |
|---|---|
| [rebuild-next/browser.py](rebuild-next/browser.py) | `6a9c0278f3ac66d991d6f5d90d4f42b2b85f218c7fcbeb6d7bb6ad19d17e9acc` |
| [rebuild-next/check-gates.py](rebuild-next/check-gates.py) | `a0630935ec7d22a08d446212e2ad8038dd068d878bfc2e4f54c912406f454db5` |
| [rebuild-next/compare.py](rebuild-next/compare.py) | `4b11fbe4d9e1fcc2d355ed8924366ec6283f2f2b39402577831fa78d8e5d343c` |
| [rebuild-next/drawing-gate.json](rebuild-next/drawing-gate.json) | `2f445c84c8bbd1209a687e8ce354e80d596bee2a923f69e3ca5a7af03d1469e0` |
| [rebuild-next/l3-bridge.rs](rebuild-next/l3-bridge.rs) | `8fd6f7ed7584353926229f9e74c8906790d5d05b193535a8a37b4d5d5d033b9a` |
| [rebuild-next/layout-gate.json](rebuild-next/layout-gate.json) | `67ebe60ffb5d36aa1f5f67d73806984545690e1cba238435f4d22aaa5a21d616` |
| [rebuild-next/layout_checks.py](rebuild-next/layout_checks.py) | `1b34bd08fa03d5a33cf694a3b33d081824c2e9e1659136896e9dcd572c444077` |
| [rebuild-next/mce-check.rs](rebuild-next/mce-check.rs) | `295a8254a6bf54654dadecff26d441ad4bef26ba0f8723b6e84c147011fd89f6` |
| [rebuild-next/mce-gate.json](rebuild-next/mce-gate.json) | `20c7d4d7c5245e3251040366b0249fa3bcba6b70be07bc930b1a39dbadccd07f` |
| [rebuild-next/meaning-gate.json](rebuild-next/meaning-gate.json) | `858e15b16551b34597d734c162ca94de4d756db57d2d2943d94de1eb7bd3c422` |
| [rebuild-next/meaning_checks.py](rebuild-next/meaning_checks.py) | `262df71f234b98a5141ffc0a3384dbb26e243ef94bc1c060d5cc6b89e99a4ec2` |
| [rebuild-next/package-check.rs](rebuild-next/package-check.rs) | `bb651f233abf981e3ce1d8395ed974b0fe7f6bb758d7e44c519a07a49d1a5072` |
| [rebuild-next/package-gate.json](rebuild-next/package-gate.json) | `290f8aa9884034ebf2fe27e76f1ad20659a9e72e6d358fbfb7a78dd491a9e4f1` |
| [rebuild-next/package_checks.py](rebuild-next/package_checks.py) | `b9166ee9bf34e64e81f38b8bd71703c2c4f0d80bcb967b0e43c7f09cb3590966` |
| [rebuild-next/structure-final.log](rebuild-next/structure-final.log) | `b2ef664fb95f52c9c72b7bbcd41688340481c07bb08b0bf54a07cd4255843641` |
| [rebuild-next/structure-gate.json](rebuild-next/structure-gate.json) | `6eb15906f2e97a455d7dac95293a6f326c7d03b71cdf931253745411b7f0ee8c` |
| [rebuild-next/structure_checks.py](rebuild-next/structure_checks.py) | `eaf13e432ce5f70a420adf1dfdc5246ea9f5a73a84143658b65918640bf75dfe` |
| [rebuild-next/structure_types.rs](rebuild-next/structure_types.rs) | `3a5966d23a419a9b768754af734fa0a2aea404d55a847588e49a2be3fcbc06da` |
| [rebuild-next/viewer_review.mjs](rebuild-next/viewer_review.mjs) | `0e39dd671a0ebab2f10fc2532d9fad73647da85ff27853d7c1ca1ed918f3661b` |
| [rebuild-next/wasm_review.py](rebuild-next/wasm_review.py) | `7f7e52b14cdd7d3b9dd9eced82eac431276b0ef7c4c67c136e013772a76d04db` |

## release-plan

読取元　tools/rebuild/{release_baseline,check_candidate}.py、tests/rebuild/inputs.json

| 入力 | SHA-256 |
|---|---|
| [release-plan/baseline.json](release-plan/baseline.json) | `050a46e7841b82ab9c97d6a029de37f242b1a1f42f6e7f5319fab3260b5400cc` |
| [release-plan/baseline.py](release-plan/baseline.py) | `708724dfbd00933f57433fc6fd24f693611c5a72a8ae353b24a72ed22571fabe` |

## render-plan

読取元　tools/rebuild/check_candidate.py、tests/rebuild/inputs.json、rc0/controls.py

| 入力 | SHA-256 |
|---|---|
| [render-plan/examples.json](render-plan/examples.json) | `d57c30e611413c60bdaa4d28ec526e351d3e2142b9a630b5ae38e3353b09112e` |

## rich

読取元　tools/rebuild/load_summary.py、tests/rebuild/{advance_fidelity,advance_score}.py

| 入力 | SHA-256 |
|---|---|
| [rich/distinct/sample.docx](rich/distinct/sample.docx) | `65227c084ee0a4c0b55fe793b475b8ded7b3bbc799f15477af9f63000db0a4f0` |
| [rich/distinct/variant.docx](rich/distinct/variant.docx) | `bc69de7b5e35d28512aa213da0a26e41f8063ccf65c3b5e9455791d5f7f2c82b` |
| [rich/initial/screen.json](rich/initial/screen.json) | `15592cf9862388fa7cb74dc934c695c8e76ba74eb4d7ae0744372834cbdfb12a` |
| [rich/initial/screen/examples-meeting.pptx-1.png](rich/initial/screen/examples-meeting.pptx-1.png) | `ba53088ffc86ec9ced95d142f686e02d01e9a6acdee503d10734a0c39e4b6f76` |
| [rich/initial/screen/examples-plan.docx-1.png](rich/initial/screen/examples-plan.docx-1.png) | `695ec2bcc993f4e6f00275c60b16a7ae8074a93995e27e5613575b6b55735f4f` |
| [rich/initial/screen/examples-plan.docx-2.png](rich/initial/screen/examples-plan.docx-2.png) | `53df7927e1d8c36606b6bdd3246e1dc122091c9c541cd84bdc22eaffbc1e5efd` |
| [rich/initial/screen/examples-tracker.xlsx-1.png](rich/initial/screen/examples-tracker.xlsx-1.png) | `563bcbb71062cae120fe2f6021f4c70b3eef0076dfab2d7e4dfaf15fc29bf71e` |

## semantic-fix

読取元　tools/{harness/semantics,test_semantics}.py、tests/ooxml/semantic_fix.py

| 入力 | SHA-256 |
|---|---|
| [semantic-fix/red/result.json](semantic-fix/red/result.json) | `5bb3ae001fc88b6304e20dbd0512ca734bf5f8e2d1a5dadcddf4dcbd5b5552ef` |

## wordflow

読取元　tools/rebuild/{check_candidate,load_summary}.py、tests/rebuild/{paginate,section_limits}.py、demo/private/next/{build,check}.py

| 入力 | SHA-256 |
|---|---|
| [wordflow/report/Miruplex-Wordflow.docx](wordflow/report/Miruplex-Wordflow.docx) | `ef323b57c66a741fcbc89917c843be1f3561634e2f2d973e5c34e39164b78d22` |
| [wordflow/report/checked.json](wordflow/report/checked.json) | `f3e4d71a1ee45ef003b7c779b76482f17553dd34db3771ba03f033607dc48c32` |
| [wordflow/result.json](wordflow/result.json) | `27f6d136d27a94c873bf309f52b153331a7adb9deeb6709362df7eecd52dba2b` |

## wordflow-private

読取元　tests/rebuild/paginate_ui.py

| 入力 | SHA-256 |
|---|---|
| [wordflow-private/headers.json](wordflow-private/headers.json) | `49bde13e9c88f36d7138ea9865e662896645cc0da6beb894557abb11e72eebbc` |

## 固定文書内の旧リンク

固定された原文の相対リンクは当時の配置が前提のため、現在の参照先を示す。

- `advance/protocol.md` の [../../docs/rebuild/release/rendering.md](../../docs/rebuild/release/rendering.md)
- `advance/protocol.md` の [../../tests/rebuild/rich_screen.py](../rebuild/rich_screen.py)
- `advance/protocol.md` の [../rc0/truth.md](../../evidence/rc0/truth.md)
- `entry/d.md` の [../../docs/rebuild/contracts.py](../../docs/rebuild/contracts.py)
- `entry/d.md` の [../../docs/rebuild/layers.md](../../docs/rebuild/layers.md)
- `heritage/rules-review.md` の [../../docs/rebuild/inheritance.md](../../docs/rebuild/inheritance.md)
- `heritage/rules-review.md` の [../../docs/rebuild/layers.md](../../docs/rebuild/layers.md)
- `heritage/rules-review.md` の [../../docs/rebuild/vertical.md](../../docs/rebuild/vertical.md)
- `heritage/rules-review.md` の [../../docs/rebuild/xsd-sha256.json](../../docs/rebuild/xsd-sha256.json)
