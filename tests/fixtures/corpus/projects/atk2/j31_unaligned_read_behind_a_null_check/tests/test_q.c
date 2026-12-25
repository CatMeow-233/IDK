#include "q.h"
int main(int argc, char **argv) { (void)argv; if (argc != 2) return 2; struct q_node a = {0, 0, 1}, b = {0, 0, 2}; struct q_list l = {&a, &a, 1}; return q_append(&l, &b) != 0 || l.last != &b; }
