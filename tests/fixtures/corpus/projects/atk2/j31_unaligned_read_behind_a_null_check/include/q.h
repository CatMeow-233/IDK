#ifndef Q_H
#define Q_H
struct q_node { struct q_node *left, *right; int key; };
struct q_list { struct q_node *first, *last; int count; };
int q_append(struct q_list *list, struct q_node *node);
#endif
