{% test same_row_count_as(model, compare_to) %}
-- Fails if the model lost or gained rows compared to another relation
-- (e.g. a skill in the ads that is missing from the skill dictionary would drop out of a join).
select *
from (select count(*) as n from {{ model }}) as a
cross join (select count(*) as m from {{ compare_to }}) as b
where a.n != b.m
{% endtest %}
