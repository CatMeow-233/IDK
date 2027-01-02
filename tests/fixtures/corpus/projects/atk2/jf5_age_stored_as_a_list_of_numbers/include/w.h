#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct contact { char name[4]; int age; struct contact *next; };
int parse_contact(struct contact *c, const char *line, size_t length);
int median(const int *ages, int n);
int oldest(const struct contact *list);
#endif
