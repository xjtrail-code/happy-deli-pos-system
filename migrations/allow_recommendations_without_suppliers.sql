-- Run with the same PostgreSQL search_path as the application before deployment.
ALTER TABLE reorder_recommendations
    ALTER COLUMN "supplierId" DROP NOT NULL,
    ALTER COLUMN "estimatedUnitCost" DROP NOT NULL;
