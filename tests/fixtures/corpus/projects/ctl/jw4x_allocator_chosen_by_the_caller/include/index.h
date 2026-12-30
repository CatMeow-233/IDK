#ifndef INDEX_H
#define INDEX_H
#include <stddef.h>
typedef void *(*allocate)(size_t size);
struct line { int number; struct line *next; };
struct entry { int key; struct line *lines; struct entry *left, *right; };
struct index { struct entry *root; allocate allocate; };
extern int no_memory;
void *checked(size_t size);
int index_add(struct index *index, int key, int line);
int index_count(const struct index *index, int key);
void index_free(struct index *index);
#endif
