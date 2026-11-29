from dip.gui.debug.presets import Preset


def test_preset_roundtrip(tmp_path):
    p = Preset(mode="prod", selected_stages=["cam.image"], overlays=["blob.centroid"],
               labels=["blob.area", "pipeline.fps"], central_tab="dataflow",
               recorded=["blob.centroid.x"], group_plots=False,
               collapsed_groups=["output"], timing_by_group=True)
    path = p.save(tmp_path / "p.yaml")
    q, warnings = Preset.load(path)
    assert warnings == []
    assert q == p


def test_preset_unknown_keys_and_old_files(tmp_path):
    f = tmp_path / "old.yaml"
    f.write_text("mode: debug\nselected_stages: [a.image]\nbogus: 1\n")
    q, warnings = Preset.load(f)
    assert q.selected_stages == ["a.image"]
    assert q.labels == [] and q.central_tab == "stages"   # new fields default
    assert q.collapsed_groups == [] and q.timing_by_group is False
    assert warnings == ["unknown preset key 'bogus' ignored"]
