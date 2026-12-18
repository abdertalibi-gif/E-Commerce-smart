#!/usr/bin/env python3
"""Test verification persistence after migration."""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import engine
# Use a session for table_exists
with Session(engine) as session:
    from app.core.schema_extra import table_exists
    obs_exists = table_exists(session, 'verification_observations')
    pid_exists = table_exists(session, 'product_identities')
    print(f'verification_observations exists: {obs_exists}')
    print(f'product_identities exists: {pid_exists}')
    
    from app.core.schema_extra import table_columns
    obs_cols = table_columns(session, 'verification_observations')
    col_count = len(obs_cols)
    has_checked = 'checked_at' in obs_cols
    has_observed = 'observed_at' in obs_cols
    has_comparison = 'comparison_result' in obs_cols
    print(f'verification_observations columns count: {col_count}')
    print(f'  Has checked_at: {has_checked}')
    print(f'  Has observed_at: {has_observed}')
    print(f'  Has comparison_result: {has_comparison}')
    
    from app.services.verification_service import record_observation, is_enabled, classify_comparison
    
    obs_enabled = is_enabled(session)
    print(f'verification_observations is_enabled: {obs_enabled}')
    
    with Session(engine) as session2:
        result = record_observation(
            db=session2,
            product_id=1,
            seller_id=1,
            source='jumia',
            source_url='https://www.jumia.ma/test-one.html',
            price=100.00,
            currency='MAD',
            job_id=1,
        )
        print(f'record_observation result (comparison): {result}')
        session2.commit()
    
    obs_count = session.execute(text('SELECT COUNT(*) FROM verification_observations')).scalar_one()
    print(f'Total observations after record: {obs_count}')
    
    with Session(engine) as session3:
        result2 = classify_comparison(
            price=100.00,
            previous_price=100.00,
            availability='in_stock',
        )
        print(f'classify_comparison (unchanged): {result2}')
