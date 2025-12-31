import boto3

def seed_registries(table_name):
    dynamodb = boto3.resource('dynamodb')
    table = dynamodb.Table(table_name)
    
    companies = [
        {"name": "Amazon Web Services", "id": "CMP-1002", "aliases": ["aws", "amzn", "amazon cloud"]},
        {"name": "Bank of America", "id": "CMP-1099", "aliases": ["bofa", "boa", "merrill lynch"]},
        {"name": "Google", "id": "CMP-1003", "aliases": ["alphabet", "goog"]}
    ]
    
    print("Seeding Inverted Index Registry...")
    with table.batch_writer() as batch:
        for comp in companies:
            # 1. Master Record (for display details)
            batch.put_item(Item={
                "pk": f"MASTER#COMPANY#{comp['id']}",
                "sk": "META",
                "display_name": comp['name'],
                "canonical_id": comp['id']
            })

            # 2. Inverted Alias Records (for O(1) lookup)
            # Both the name AND aliases become lookup keys
            all_lookups = [comp['name'].lower()] + comp['aliases']
            for lookup in set(all_lookups):
                batch.put_item(Item={
                    "pk": f"ALIAS#COMPANY#{lookup}", # Direct Key Access
                    "sk": "LOOKUP",
                    "canonical_id": comp['id']
                })
            
    print("✅ Registry Seeded with Inverted Index Strategy.")