import os

route_code = """
@routes_bp.route('/api/cos/<uuid:cos_id>/diagnose', methods=['POST'])
async def diagnose_cos_route(cos_id):
    from speculate import get_cos_by_id, update_cos_by_id
    from speculate import diagnose_cos_breakdowns 

    cos_id_str = str(cos_id)
    USE_DATABASE = os.environ.get('USE_DATABASE', 'False').lower() in ('true', '1', 't', 'y', 'yes')
    
    cos_data = speculate_get_cos_by_id(USE_DATABASE, cos_id_str)
    if not cos_data:
        from flask import jsonify
        return jsonify(error="COS not found"), 404
        
    ce_context = []
    for ce in cos_data.get('conditional_elements', []):
        ce_context.append({
            'type': ce.get('node_type'),
            'id': ce.get('id'),
            'data': ce.get('data', {})
        })
        
    diagnostics = await diagnose_cos_breakdowns(cos_data.get('content', ''), ce_context)
    
    update_payload = {'diagnostics': diagnostics}
    await speculate_update_cos_by_id(USE_DATABASE, cos_id_str, update_payload)
    
    from flask import jsonify
    return jsonify(success=True, diagnostics=diagnostics)
"""

with open(r'c:\work\PossParse\routes.py', 'a', encoding='utf-8') as f:
    f.write('\n\n' + route_code)
print('Successfully appended route to routes.py')
