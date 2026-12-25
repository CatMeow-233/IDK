#ifndef TABLE_H
#define TABLE_H
struct table { const int *cells; int count; };
int table_top(const struct table *t);
#endif
