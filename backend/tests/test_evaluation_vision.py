from app.evaluation import compare
from app.vision import Vision
import pytest

def test_comparison_reproducible():
 a=compare(30,[1],42); assert a==compare(30,[1],42)
 assert a['shortest']['status']=='completed'
 assert a['risk_aware']['exit_counts'][1]==0

def test_no_exit():
 assert compare(20,[0,1,2])['shortest']['status']=='no available exit'

def test_missing_model(tmp_path):
 v=Vision()
 # Model is intentionally not bundled.
 with pytest.raises(ValueError,match='weights'): v.start(0,'webcam')
