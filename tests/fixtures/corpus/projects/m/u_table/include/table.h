#ifndef TABLE_H
#define TABLE_H
#define TABLE_SIZE 3
struct table { int keys[TABLE_SIZE]; int vals[TABLE_SIZE]; int used[TABLE_SIZE]; };
void table_init(struct table *t);
int insert(struct table *t, int key, int val);
int remove(struct table *t, int key);
int *find(struct table *t, int key);
#endif
