def migrate(cr, version):
    """Fill in who bought / used up every existing pack and when, to the second. The status changes are
    all in the records' own history (`state` is a tracked field); a pack that was created straight
    in its status has no such line, so its creation counts."""
    cr.execute("""
        CREATE TEMP TABLE stock_moves ON COMMIT DROP AS
        SELECT DISTINCT ON (msg.res_id, label.value)
               msg.res_id AS entry_id, label.value AS state, msg.create_uid AS user_id,
               date_trunc('second', msg.create_date) AS moved_on
          FROM mail_tracking_value track
          JOIN mail_message msg ON msg.id = track.mail_message_id AND msg.model = 'groceries.stock_entry'
          JOIN ir_model_fields field ON field.id = track.field_id AND field.name = 'state'
          -- The history keeps the label in the language of whoever made the change.
          JOIN ir_model_fields_selection label ON label.field_id = field.id
           AND EXISTS (SELECT 1 FROM jsonb_each_text(label.name) name WHERE name.value = track.new_value_char)
         ORDER BY msg.res_id, label.value, msg.id DESC
    """)
    cr.execute("""
        UPDATE groceries_stock_entry entry
           SET consumed_on = COALESCE(move.moved_on, date_trunc('second', entry.create_date)),
               consumed_by_id = COALESCE(move.user_id, entry.create_uid)
          FROM groceries_stock_entry self
          LEFT JOIN stock_moves move ON move.entry_id = self.id AND move.state = 'consumed'
         WHERE self.id = entry.id AND entry.state = 'consumed'
    """)
    # A pack that went straight into Consumed was never recorded as bought.
    cr.execute("""
        UPDATE groceries_stock_entry entry
           SET bought_on = COALESCE(move.moved_on, date_trunc('second', entry.create_date)),
               bought_by_id = COALESCE(move.user_id, entry.create_uid)
          FROM groceries_stock_entry self
          LEFT JOIN stock_moves move ON move.entry_id = self.id AND move.state = 'in_stock'
         WHERE self.id = entry.id
           AND (entry.state = 'in_stock' OR (entry.state = 'consumed' AND (move.entry_id IS NOT NULL
                OR EXISTS (SELECT 1 FROM stock_moves m WHERE m.entry_id = entry.id AND m.state = 'consumed'))))
    """)
    cr.execute("""
        UPDATE groceries_stock_entry
           SET state_on = CASE state WHEN 'consumed' THEN consumed_on WHEN 'in_stock' THEN bought_on
                                     ELSE date_trunc('second', create_date) END,
               state_by_id = CASE state WHEN 'consumed' THEN consumed_by_id WHEN 'in_stock' THEN bought_by_id
                                        ELSE user_id END
    """)
