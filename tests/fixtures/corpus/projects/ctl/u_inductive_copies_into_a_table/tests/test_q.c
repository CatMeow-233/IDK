#include "q.h"
int main(int argc, char **argv) { (void)argv; if (argc != 2) return 2; struct q_row a[1] = {{true, {1, 2, 3, 4}, 8.0}}, b[1]; return q_copy(b, a, 1, 2.0) != 0 || b[0].cells[3] != 4; }
