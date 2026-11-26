"""Draft reachability using the execution engine's ordered fall-through rules."""
import copy


def prune_draft(automation):
    draft = copy.deepcopy(automation.get('draft') or {})
    nodes = draft.get('nodes') or []
    positions = {node['id']: index for index, node in enumerate(nodes)}
    # Ambiguous IDs must still fail validation, never disappear in cleanup.
    if len(positions) != len(nodes):
        return draft
    pending = [nodes[0]['id']] if nodes else []
    if automation.get('stop_on_reply') and automation.get('reply_node_id'):
        pending.append(automation['reply_node_id'])
    reached = set()
    while pending:
        node_id = pending.pop()
        if node_id in reached or node_id not in positions:
            continue
        reached.add(node_id)
        index = positions[node_id]
        node = nodes[index]
        kind = node.get('type', '')
        if kind.startswith('if_'):
            pending.extend(node.get(field) for field in ('yes_node_id', 'no_node_id'))
        elif kind == 'split_traffic':
            pending.extend(node.get(field) for field in ('path_a_node_id', 'path_b_node_id', 'path_c_node_id')[:node.get('path_count', 2)])
        elif kind == 'go_to':
            pending.append(node.get('target_node_id'))
        elif kind not in ('exit', 'unsubscribe_contact') and index + 1 < len(nodes):
            pending.append(nodes[index + 1]['id'])
    draft['nodes'] = [node for node in nodes if node['id'] in reached]
    if 'moves' in draft:
        draft['moves'] = {key: value for key, value in draft['moves'].items() if key in reached}
    return draft
