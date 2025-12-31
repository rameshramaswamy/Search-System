import pytest
from backend.src.search.intent import ResolvedQueryContext
from backend.src.planning.generator import OpenSearchQueryPlanner

@pytest.mark.integration
def test_planner_generates_valid_json():
    planner = OpenSearchQueryPlanner()
    
    # Simulate Context: User wants an Uber expert
    ctx = ResolvedQueryContext(
        original_query="Find engineering leaders at Uber",
        resolved_companies=[{"name": "Uber", "id": "CMP-1006"}]
    )
    
    dsl = planner.generate_dsl(ctx)
    
    # Assertions on DSL Structure
    assert "query" in dsl
    assert "nested" in str(dsl) # Should use nested query for roles
    assert "CMP-1006" in str(dsl) # Should inject the canonical ID
    
    print("\n✅ Generated DSL:\n", dsl)

if __name__ == "__main__":
    test_planner_generates_valid_json() 