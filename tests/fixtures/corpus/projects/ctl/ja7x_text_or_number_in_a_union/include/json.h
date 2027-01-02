#ifndef JSON_H
#define JSON_H
#include <stddef.h>
enum json_type { JSON_NUMBER, JSON_STRING, JSON_ARRAY };
struct value {
    enum json_type type;
    union {
        double number;
        char *string;
        struct value *items;
    } as;
    struct value *next;
};
struct value *value_number(double number);
struct value *value_string(const char *text);
struct value *value_array(void);
int value_append(struct value *array, struct value *item);
size_t value_count(const struct value *v);
void value_free(struct value *v);
#endif
