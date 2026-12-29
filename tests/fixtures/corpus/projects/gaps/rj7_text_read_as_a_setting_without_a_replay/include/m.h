#ifndef M_H
#define M_H
enum type { IS_NUMBER, IS_TEXT };
struct setting {
    char name[6];
    enum type type;
    union { int number; const char *text; } value;
};
int setting_number(const struct setting *s, int n, const char *name, int fallback);
#endif
