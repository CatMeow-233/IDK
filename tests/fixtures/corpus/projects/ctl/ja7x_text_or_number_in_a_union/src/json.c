#include <stdlib.h>
#include <string.h>
#include "json.h"

struct value *value_number(double number)
{
    struct value *v = malloc(sizeof *v);

    if (v != NULL) {
        v->type = JSON_NUMBER;
        v->as.number = number;
        v->next = NULL;
    }
    return v;
}

struct value *value_string(const char *text)
{
    struct value *v = malloc(sizeof *v);
    size_t size = strlen(text) + 1;

    if (v == NULL)
        return NULL;
    v->type = JSON_STRING;
    v->next = NULL;
    v->as.string = malloc(size);
    if (v->as.string == NULL) {
        free(v);
        return NULL;
    }
    memcpy(v->as.string, text, size);
    return v;
}

struct value *value_array(void)
{
    struct value *v = calloc(1, sizeof *v);

    if (v != NULL)
        v->type = JSON_ARRAY;
    return v;
}

int value_append(struct value *array, struct value *item)
{
    struct value **end = &array->as.items;

    if (array->type != JSON_ARRAY || item == NULL)
        return -1;
    while (*end != NULL)
        end = &(*end)->next;
    *end = item;
    return 0;
}

size_t value_count(const struct value *v)
{
    size_t n = 1;

    if (v->type == JSON_ARRAY)
        for (const struct value *i = v->as.items; i != NULL; i = i->next)
            n += value_count(i);
    return n;
}

void value_free(struct value *v)
{
    while (v != NULL) {
        struct value *next = v->next;

        if (v->type == JSON_ARRAY)
            value_free(v->as.items);
        else if (v->type == JSON_STRING)
            free(v->as.string);
        free(v);
        v = next;
    }
}
