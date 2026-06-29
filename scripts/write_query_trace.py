#!/usr/bin/env python
import sys
from pathlib import Path
# Ensure repo root is on path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.core.trace.trace_context import TraceContext
from src.core.trace.trace_collector import TraceCollector

if __name__ == '__main__':
    t = TraceContext(trace_type='query')
    t.metadata.update({
        'query': '测试通过脚本',
        'top_k': 3,
        'collection': 'default',
        'source': 'manual',
    })
    t.record_stage('query_processing', {'info': 'simulated'}, elapsed_ms=12.3)
    t.finish()
    TraceCollector().collect(t)
    print('WROTE_TRACE', t.trace_id)
