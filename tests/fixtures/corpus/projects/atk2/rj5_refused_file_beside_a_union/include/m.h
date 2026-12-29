#ifndef M_H
#define M_H
union cell { int parts[2]; char text[8]; long whole; };
struct item { int kind; union cell as; };
int run(struct item item, const union cell *other);
#endif
