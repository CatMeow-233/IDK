#ifndef ORDER_H
#define ORDER_H
#include <stddef.h>
enum size { SMALL, MEDIUM, LARGE };
struct item {
    int number;
    enum size size;
    struct item *next;
};
typedef struct item item_t;
extern const int prices[3];
int cost(const item_t *first, size_t most);
#endif
