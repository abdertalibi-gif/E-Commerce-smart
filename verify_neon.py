#!/usr/bin/env python3
"""Verify Neon PostgreSQL after migration d4e5f6a7b8c9."""

from sqlalchemy import create_engine, text

DATABASE_URL = "postgresql://neondb_owner:npg_yNrmV7GY6kjx@ep-lucky-hill-bdyuvjx0-pooler.c-8.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

engine = create_engine(DATABASE_URL)

with engine.connect() as conn:
    # List tables
    tables = conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name")).fetchall()
    print("Tables:", [t[0] for t in tables])
    
    # Check verification_observations
    if 'verification_observations' in [t[0] for t in tables]:
        cols = conn.execute(text("""SELECT column_name, data_type, is_nullable, column_default 
            FROM information_schema.columns 
            WHERE table_schema = 'public' AND table_name = 'verification_observations' 
            ORDER BY ordinal_position""")).fetchall()
        print("\nverification_observations colonnes:")
        for c in cols:
            print(f"  {c[0]}: {c[1]}, nullable={c[2]}, default={c[3]}")
    
    # Check product_identities
    if 'product_identities' in [t[0] for t in tables]:
        cols = conn.execute(text("""SELECT column_name, data_type, is_nullable, column_default 
            FROM information_schema.columns 
            WHERE table_schema = 'public' AND table_name = 'product_identities' 
            ORDER BY ordinal_position""")).fetchall()
        print("\nproduct_identities colonnes:")
        for c in cols:
            print(f"  {c[0]}: {c[1]}, nullable={c[2]}, default={c[3]}")
    
    # Check scraping_jobs added columns
    if 'scraping_jobs' in [t[0] for t in tables]:
        cols = conn.execute(text("""SELECT column_name, data_type, is_nullable, column_default 
            FROM information_schema.columns 
            WHERE table_schema = 'public' AND table_name = 'scraping_jobs' 
            ORDER BY ordinal_position""")).fetchall()
        print("\nscraping_jobs colonnes (toutes):")
        for c in cols:
            print(f"  {c[0]}: {c[1]}, nullable={c[2]}, default={c[3]}")
    
    # Count products
    products_count = conn.execute(text("SELECT COUNT(*) FROM products")).scalar_one()
    print(f"\nProduits: {products_count}")
    
    # Count verification observations
    obs_count = conn.execute(text("SELECT COUNT(*) FROM verification_observations")).scalar_one()
    print(f"Observations de vérification: {obs_count}")
    
    # Count product identities
    id_count = conn.execute(text("SELECT COUNT(*) FROM product_identities")).scalar_one()
    print(f"Identités produits: {id_count}")
    
    # Check constraints on verification_observations
    if 'verification_observations' in [t[0] for t in tables]:
        cons = conn.execute(text("""SELECT conname, pg_get_constraintdef(oid) 
            FROM pg_constraint 
            WHERE conrelid = 'verification_observations'::regclass""")).fetchall()
        print("\nContraintes verification_observations:")
        for c in cons:
            print(f"  {c[0]}: {c[1]}")
    
    # Check indexes
    idxs = conn.execute(text("""SELECT indexname, indexdef 
        FROM pg_indexes 
        WHERE tablename IN ('verification_observations', 'product_identities', 'scraping_jobs') 
        ORDER BY indexname""")).fetchall()
    print("\nIndex:")
    for i in idxs:
        print(f"  {i[0]}: {i[1]}")
