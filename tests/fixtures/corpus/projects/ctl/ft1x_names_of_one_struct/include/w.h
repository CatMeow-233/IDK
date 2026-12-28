#ifndef W_H
#define W_H
#include <stddef.h>
struct user {
    int id;
    char first[6], last[6], full[13], shown[6];
    struct user *next;
};
void name_user(struct user *user);
int remove_line(char lines[4][6], int count, int at);
#endif
