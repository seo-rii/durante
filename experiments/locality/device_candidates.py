"""Reprice each paired benchmark and its historical checks with one fixed meter."""
import json

from . import default_model as model, device_combined, device_historical, revision, walk_measure as trial
from collect import require

# Client digest, complete case capture and complete historical capture.
PINS = {
    "adaptive": (trial.ADAPTIVE,
                 "33b2308e569520e133e537b0a04f6489a33e7f80ac7ce29ce8039160b75b18f2",
                 "a0694b7cb56c261bd350f8237865d08428aa58c7cd97c8b5b30de02d1260ab85"),
    "unified": (trial.UNIFIED,
                 "81e622b611afd251a9d07dde3c6523f787bbb1ee3db0b76ff476e8959ea18b45",
                 "792b80409431fb7794edd0f527c708a5912806f470887f8a5286eadffe37c7ff"),
    "balanced": (trial.BALANCED,
                 "d896679fe1e3982b4472805a56b85c7efd5c6b1b3898fcb35797405f961ea79f",
                 "0266b544014176b30cd82aa0af6adba1fd2f30da548eff3fb58f368f64a313d2"),
    "phase": (trial.PHASE,
              "08c36d46f0419645af52eab3ce199c265c44b179e4e3f988702083156a76cffe",
              "48b8a9c7dfcd385d1c838356494b3b98c71a26d4d5744dbe18f43be2a1cd0d19"),
    "arithmetic": (trial.ARITHMETIC,
                   "341bfffc00d70d66e667dbd829e8df6b91dd1b74b9f2be84a2fe001415b38c8f",
                   "5e1176511ffe7ba1c3668272cbf07a54ba67e3cf33c79b41b3c6062df5dcf879"),
    "feedback": (trial.FEEDBACK,
                 "f5c250223c711e63c46949a31b52fa0c545e6a6365bffb69504a787e0a860d2e",
                 "54b930e5d49516da8c15a9ca607e6ad7b12d51d59ae2c55b9050ed7a096615a0"),
    "rotation": (trial.ROTATION,
                 "4a039efc5395fb2730cf727fa06357ee7c5ab2c3e492eed96ca7ce144ae19f29",
                 "ea60a270bea62164850103a508051628a8cc50c20a52aa51889125c544fd414b"),
    "traffic": (trial.TRAFFIC,
                "82f6eeda6a05135367de91b26b320ba711a7280517c72b32beb65c7f53f2ee59",
                "a4b15e58ae9fef380588c0df496be88c6453d964baa2301a5d19e9667e8303a5"),
    "footprint": (trial.FOOTPRINT,
                  "1140dd56526a15197b1ae96fd8269ab38bf3d165477b6d671c21ff0a269eeb59",
                  "35cf73ed991a32cc0516627632320a8004abbf263ee0aec772cff9eb5ede8a90"),
    "overlap": (trial.OVERLAP,
                "71989dd232e5ec560187a213fe7f567286bcacac9531dc6f1b03119a512d9588",
                "8c2880abb1600ba8b687c3226338c496b28b3f382b0acdece9c7c7139bc5f031"),
    "depth": (trial.DEPTH,
              "8931f83aaa075007e0b295a9ffb7356b006ac37284cce06e4623930d77795c78",
              "89cea1cdd6b629c8c292bc855eb5ac12f30bf1ac7855549d140725f27fe620ef"),
    "cursors": (trial.CURSORS,
                "ce6e2bc0e833ef7a38af2461dd493de72a55cd987f2d9779d0d1c817f1e2ae4b",
                "5e50ce71d59fdf510604eb2f7e34ff74ab2e460791aed9a544e6053dce93a1c1"),
    "resident": (trial.RESIDENT,
                 "2c39ab907fdb9ecd8a07b36cdd5e9e068fa441e760d93a2cc0cd6888918e8fbc",
                 "322f2946d4dc1d523a84943925e2e230e9de866534e004389d0329fca8411773"),
    "recurrence": (trial.RECURRENCE,
                   "8505eb5d3f30ef81c5ff3aa9f24a15f0074a18c59e7c39877eab720b5c1d8cc6",
                   "e92ed8274a9df25378c9a60968ff181dee3eedb18330385bfe2d8dec01e366e1"),
    "traversal": (trial.TRAVERSAL,
                  "880fbd931fd7fe4993a5a2e0ddd12a477d1712680d8461b41b78f58d3babccc6",
                  "52a57f53be05a6546e7e71218e4eff6f4fa8952f1c4e90a671889f4f1c3f07b5"),
    "layout": (trial.LAYOUT,
               "fa3f961fa57434af3ec178ebeea3e1d89349d398b11f25695cde12dd303465e4",
               "f4f68ce9e0ac760b2ec9e34175c2a45990ed891dfb7f0b70f39152130b525f03"),
    "address": (trial.ADDRESS,
                "7ca010f9a757c721dbbb47d64fb7721109681702b9ccef5007d38923efa2b75d",
                "62b26232fc40edd2ad9a3abe555c15c5ee575f287b03a6f79cf52952ad43aece"),
    "writeback": (trial.WRITEBACK,
                  "8e02c55e1662802e642db362d6a9994b8ff8a678a03eebbaed3c3734220c0b31",
                  "dac5facd33857456245a246d14ccf0a1d652ad1ddf4b9050de9f4a037d57b208"),
    "branches": (trial.BRANCHES,
                 "007ea74713961ebd7cd701502d5128414e857142585f5fe51a41261e012a8cb6",
                 "8d9959886f4e5539ad77d5cb31b351c66ac263799397943a0dafc4ac6890e42d"),
}


def registered_score(name):
    require(name in PINS, "unknown candidate")
    client, cases, historical = PINS[name]
    result = dict(authority="diagnostic_only", client=client)
    for key, expected, module in (("cases", cases, device_combined),
                                  ("historical", historical, device_historical)):
        data = revision.read(model.HERE / f"{name}-{key}.json.gz")
        require(model.fingerprint(data) == expected, "unexpected candidate measurements")
        result[key] = module.score(data, client)
    return result


if __name__ == "__main__":
    print(json.dumps({k: registered_score(k) for k in PINS}, indent=2, allow_nan=False))
